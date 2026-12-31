"""Offline checks for the VAVOO.TO cache using real SQLite files."""

import importlib
import os
import random
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

RESOURCES = Path(__file__).resolve().parents[1] / "plugin.video.vavooto" / "resources"
KODI = ("xbmc", "xbmcaddon", "xbmcgui", "xbmcplugin", "xbmcvfs", "resolveurl", "infotagger", "infotagger.listitem",
        "requests", "urllib3", "dateutil", "dateutil.parser")
MB = 1024 * 1024


class CacheTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.profile = temp.name
        self.db = os.path.join(temp.name, "cache.db")
        self.settings = {"comp": "false", "cache_mb": "10", "debug": "false"}
        self.props = {}
        self.load()

    def load(self):
        kodi = {name: MagicMock() for name in KODI}
        addon = kodi["xbmcaddon"].Addon.return_value
        addon.getSetting.side_effect = lambda key: self.settings.get(key, "")
        addon.getAddonInfo.side_effect = lambda key: self.profile
        addon.getLocalizedString.return_value = "%s %s"
        kodi["xbmcvfs"].translatePath.side_effect = lambda path: path
        home = kodi["xbmcgui"].Window.return_value
        home.getProperty.side_effect = lambda key: self.props.get(key, "")
        home.setProperty.side_effect = self.props.__setitem__
        home.clearProperty.side_effect = lambda key: self.props.pop(key, None)
        patcher = patch.dict(sys.modules, kodi)
        patcher.start()
        self.addCleanup(patcher.stop)
        path = patch.object(sys, "path", [str(RESOURCES)] + sys.path)
        path.start()
        self.addCleanup(path.stop)
        for name in ("vavoo.utils", "vavoo.meta", "vavoo"):
            sys.modules.pop(name, None)
        self.u = importlib.import_module("vavoo.utils")
        self.addCleanup(self.u._db().close)
        return self.u

    def keys(self):
        return {k for (k,) in self.u._db().execute("SELECT key FROM cache")}

    def test_expired_entry_is_kept_but_only_served_as_stale(self):
        self.u.set_cache("a", {"x": 1}, 1)
        self.u._db().execute("UPDATE cache SET expires = 1, last_access = 1")
        self.props.clear()
        self.assertEqual(self.u.get_cache("a"), (False, None))
        self.u.clear(auto=True)
        self.assertEqual(self.u.get_cache("a", stale=True), (True, {"x": 1}))
        self.assertEqual(self.u.get_cache("a"), (False, None))

    def test_size_limit_evicts_least_recently_used(self):
        self.u.set_cache("history", "h" * MB)
        con = self.u._db()
        con.execute("UPDATE cache SET last_access = 0")
        for i in range(8):
            self.u.set_cache("k%d" % i, "x" * MB, 1)
            con.execute("UPDATE cache SET last_access = ? WHERE key = ?", (i + 1, "k%d" % i))
        self.assertEqual(len(self.keys()), 9)
        self.assertTrue(self.u.get_cache("k0")[0])  # Lesen schuetzt k0
        self.u.set_cache("new", "x" * MB, 1)
        keys = self.keys()
        self.assertLessEqual({"history", "k0", "new", "k7"}, keys)
        self.assertNotIn("k1", keys)
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.assertLess(os.path.getsize(self.db), 10 * MB)

    def test_many_small_entries_and_reduced_limit(self):
        self.settings["cache_mb"] = "20"
        con = self.u._db()
        con.execute("BEGIN")
        for i in range(12000):
            self.u._db_write("s%d" % i, int(time.time()) + 999, "y" * random.randint(100, 2500))
        con.execute("COMMIT")
        self.u._trim_cache()
        self.assertEqual(len(self.keys()), 12000)
        self.settings["cache_mb"] = "10"
        self.u.clear(auto=True)
        pages = con.execute("PRAGMA page_count").fetchone()[0] * con.execute("PRAGMA page_size").fetchone()[0]
        self.assertLessEqual(pages, 9.1 * MB)
        self.assertGreater(pages, 7 * MB)
        self.assertIn("s11999", self.keys())

    def test_oversized_new_entry_and_protected_entries_survive(self):
        self.u.set_cache("old", 1, 1)
        self.u.set_cache("last", "z" * (11 * MB), 1)
        self.assertEqual(self.keys(), {"last"})
        self.u.set_cache("forever", "z" * (11 * MB))
        self.u.clear(auto=True)
        self.assertEqual(self.keys(), {"forever"})

    def test_existing_database_is_converted(self):
        self.u._db().close()
        for name in os.listdir(self.profile):
            os.remove(os.path.join(self.profile, name))
        old = sqlite3.connect(self.db, isolation_level=None)
        old.execute("PRAGMA journal_mode=WAL")
        old.execute("CREATE TABLE cache (key TEXT PRIMARY KEY, expires INTEGER, value BLOB)")
        old.execute("INSERT INTO cache VALUES ('a', NULL, '5')")
        old.close()
        self.props.clear()
        self.load()
        self.assertEqual(self.u._db().execute("PRAGMA auto_vacuum").fetchone()[0], 1)
        self.assertEqual(self.u.get_cache("a"), (True, 5))

    def test_limit_setting(self):
        for value, expected in (("", 50), ("120.0", 120), ("0", 10), ("9999", 1000)):
            self.settings["cache_mb"] = value
            self.assertEqual(self.u._cache_limit(), expected * MB)

    def test_metadata_falls_back_to_stale_entry(self):
        meta = importlib.import_module("vavoo.meta")
        self.u.set_cache({"mhub_item": "movie.1"}, {"id": "movie.1"}, 1)
        self.u._db().execute("UPDATE cache SET expires = 1")
        self.props.clear()
        meta.mhub_tmdb_get = MagicMock(side_effect=OSError)
        meta.L = lambda string_id: "%s" * (3 if string_id == 30557 else 2)
        self.assertEqual(meta.mhub_item("movie.1"), {"id": "movie.1"})
        self.assertIsNone(meta.mhub_item("movie.2"))
        self.assertEqual(meta.season_episodes("series.3", 1, {}), [])


if __name__ == "__main__":
    unittest.main()
