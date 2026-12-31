"""Offline checks for the Kodi autocomplete cache using real SQLite files."""

import importlib.util
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch


MODULE = Path(__file__).resolve().parents[1] / "script.module.autocompletion" / "lib" / "AutoCompletion.py"
MB = 1024 * 1024


class CacheTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.profile = Path(temp.name) / "profile"
        self.path = self.profile / "autocomplete.db"
        kodi = {name: Mock() for name in ("xbmc", "xbmcaddon", "xbmcgui", "xbmcvfs")}
        kodi["xbmcvfs"].translatePath.return_value = str(self.profile)
        kodi["xbmc"].getCondVisibility.return_value = False
        spec = importlib.util.spec_from_file_location("AutoCompletion", MODULE)
        self.ac = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, kodi):
            spec.loader.exec_module(self.ac)
        self.ac.SETTING = Mock(return_value="de")
        self.ac.get_http = Mock(return_value='["test", ["Test", "Test 2"]]')

    def test_one_file_and_separate_queries(self):
        for provider in ("Google", "YouTube", "Bing", "TMDb"):
            self.ac.SETTING.side_effect = {"autocomplete_provider": provider, "autocomplete_lang": "de"}.get
            if provider == "TMDb":
                self.ac.get_http.return_value = json.dumps({"results": [
                    {"media_type": "movie", "title": "Test"}, {"media_type": "tv", "name": "Test 2"}
                ]})
            for limit in (1, 2):
                self.assertEqual(len(self.ac.get_autocomplete_items("test", limit)), limit)
        self.ac.SETTING.side_effect = {"autocomplete_provider": "TMDb", "autocomplete_lang": "fr"}.get
        self.ac.get_autocomplete_items("test")
        self.ac.get_autocomplete_items("été & 'x'")
        self.assertEqual(self.ac.get_http.call_count, 6)
        self.assertEqual(list(self.profile.iterdir()), [self.path])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM responses").fetchone(), (6,))

    def test_case_insensitive_cache_preserves_titles_and_special_characters(self):
        self.ac.SETTING.side_effect = {"autocomplete_provider": "TMDb", "autocomplete_lang": "de"}.get
        self.ac.get_http.return_value = json.dumps({"results": [
            {"media_type": "movie", "title": "Die Straße"},
            {"media_type": "movie", "title": "DIE STRASSE"},
            {"media_type": "tv", "name": "Österreich"},
        ]})
        for term in ("Öl & Straße+", "ÖL & STRASSE+", "öl & straße+"):
            items = self.ac.get_autocomplete_items(term)
            self.assertEqual([x["search_string"] for x in items], ["Die Straße", "Österreich"])
        self.ac.get_http.assert_called_once()
        self.ac.get_autocomplete_items("öl & straße ")
        self.assertEqual(self.ac.get_http.call_count, 2)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM responses").fetchone(), (2,))

    def test_text_cache_is_ignored(self):
        url = "https://www.themoviedb.org/search/multi?language=de&query=test"
        old = self.profile / "TMDB" / (self.ac.hashlib.md5(url.encode()).hexdigest() + ".txt")
        old.parent.mkdir(parents=True)
        old.write_text('{"results": []}', encoding="utf-8")
        with patch.object(self.ac.os, "scandir", side_effect=AssertionError("unexpected scan")):
            self.ac.get_JSON_response(url, folder="TMDB")
            self.ac.get_JSON_response(url, folder="TMDB")
        self.ac.get_http.assert_called_once()
        self.assertEqual(old.read_text(encoding="utf-8"), '{"results": []}')

    def test_library_and_addons_match_unicode(self):
        self.profile.mkdir()
        with closing(sqlite3.connect(self.profile / "MyVideos131.db")) as db, db:
            db.execute("CREATE TABLE movie(c00)")
            db.execute("INSERT INTO movie VALUES ('Die Straße Übersee')")
        self.ac.xbmc.executeJSONRPC.return_value = json.dumps({
            "result": {"addons": [{"name": "Die Straße Übersee"}]}
        })
        for source in ("library", "addons"):
            for term in ("STRASSE", "übersee"):
                items = self.ac.get_autocomplete_items(term, source=source)
                self.assertEqual([r["label"] for r in items], ["Die Straße Übersee"])
        self.ac.get_http.assert_not_called()

    def test_cache_size_setting(self):
        for value, expected in [(None, 50), ("", 50), ("bad", 50), ("1", 1), ("100", 100)]:
            self.ac.SETTING.return_value = value
            self.assertEqual(self.ac._cache_limit(), expected * MB)

    def test_migrate_old_cache_and_ignore_expiry(self):
        self.profile.mkdir()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA auto_vacuum = NONE")
            db.execute("CREATE TABLE responses (cache_key BLOB PRIMARY KEY, saved_at REAL NOT NULL, "
                       "expires_at REAL NOT NULL, response TEXT NOT NULL)")
            db.execute("CREATE INDEX responses_expiry ON responses(expires_at)")
            for i in range(3):
                key = self.ac.hashlib.sha256(f"\0{i}".encode()).digest()
                db.execute("INSERT INTO responses VALUES (?, ?, ?, ?)", (key, i, 123, json.dumps([i])))
        for i in range(3):
            self.assertEqual(self.ac.get_JSON_response(str(i)), [i])
        self.ac.get_http.assert_not_called()
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA auto_vacuum").fetchone(), (1,))
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM responses").fetchone(), (3,))

    def test_evict_least_recently_used_and_shrink_file(self):
        query = self.ac.get_JSON_response
        self.ac.SETTING.return_value = "1"
        self.ac.get_http.return_value = json.dumps(["x" * 80000])
        for i in range(10):
            query(str(i))
        query("0")
        for i in range(10, 20):
            query(str(i))
            self.assertLess(self.path.stat().st_size, MB)
            if self.path.stat().st_size < 850000:
                break
        calls = self.ac.get_http.call_count
        query("0")
        self.assertEqual(self.ac.get_http.call_count, calls)
        query("1")
        self.assertEqual(self.ac.get_http.call_count, calls + 1)

    def test_lowering_limit_applies_on_hit(self):
        self.ac.SETTING.return_value = "3"
        self.ac.get_http.return_value = json.dumps(["ü" * 40000], ensure_ascii=False)
        for i in range(25):
            self.ac.get_JSON_response(str(i))
        self.assertGreater(self.path.stat().st_size, MB)
        self.ac.SETTING.return_value = "1"
        self.ac.get_JSON_response("0")
        self.assertLess(self.path.stat().st_size, MB)
        self.ac.get_JSON_response("0")
        self.assertEqual(self.ac.get_http.call_count, 25)

    def test_oversized_response_does_not_flush_cache(self):
        self.ac.SETTING.return_value = "1"
        old = self.ac.get_JSON_response("a")
        self.ac.get_http.return_value = json.dumps(["x" * MB])
        self.assertEqual(self.ac.get_JSON_response("b"), ["x" * MB])
        self.assertEqual(self.ac.get_JSON_response("a"), old)
        self.assertEqual(self.ac.get_http.call_count, 2)
        self.assertLess(self.path.stat().st_size, MB)

    def test_recovers_invalid_json(self):
        query = self.ac.get_JSON_response
        query("a")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE responses SET response = 'broken'")
        self.ac.get_http.return_value = '["new"]'
        self.assertEqual(query("a"), ["new"])
        self.assertEqual(query("a"), ["new"])
        self.assertEqual(self.ac.get_http.call_count, 2)

    def test_replaces_damaged_database(self):
        self.profile.mkdir()
        self.path.write_bytes(b"not a database" * 1000)
        for _ in range(2):
            self.assertEqual(self.ac.get_JSON_response("a"), ["test", ["Test", "Test 2"]])
        self.ac.get_http.assert_called_once()

    def test_local_dictionary(self):
        text = "die\nab\nStraße\nstrasse\nStrand\nStrom\n"
        opened = self.ac.xbmcvfs.File.return_value
        opened.__enter__ = Mock(return_value=Mock(read=Mock(return_value=text)))
        opened.__exit__ = Mock(return_value=False)
        items = self.ac.LocalDictProvider(limit=2).get_predictions("die STR")
        self.assertEqual([x["label"] for x in items], ["die Straße", "die Strand"])
        self.assertEqual(self.ac.LocalDictProvider().get_predictions("die "), [])

    def test_hebrew_is_sent_in_logical_order(self):
        title = "netflix \u05e9\u05dc\u05d5\u05dd"
        self.ac.get_http.return_value = json.dumps(["", [title]])
        items = self.ac.get_autocomplete_items("netflix", provider="google")
        self.assertEqual(items, [{"label": title, "search_string": title}])

    def test_locked_database_does_not_prevent_live_results(self):
        query = self.ac.get_JSON_response
        query("a")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("BEGIN EXCLUSIVE")
            self.ac.get_http.return_value = '["live"]'
            self.assertEqual(query("b"), ["live"])
        self.assertEqual(query("a"), ["test", ["Test", "Test 2"]])

    def test_hidden_input_does_not_touch_cache_or_network(self):
        self.ac.xbmc.getCondVisibility.return_value = True
        self.assertEqual(self.ac.get_autocomplete_items("secret"), [])
        self.ac.get_http.assert_not_called()
        self.assertFalse(self.profile.exists())

    def test_explicit_provider_and_missing_setting(self):
        self.ac.SETTING = Mock(return_value="TMDb")
        items = self.ac.get_autocomplete_items("test", provider="google")
        self.assertEqual([x["label"] for x in items], ["Test", "Test 2"])
        self.ac.get_http.assert_called_once()
        self.assertIn("clients1.google.com", self.ac.get_http.call_args[0][0])

        self.ac.SETTING = Mock(return_value=None)
        self.ac.xbmcvfs.File.side_effect = OSError("missing")
        self.assertEqual(self.ac.get_autocomplete_items("test"), [])

    def test_get_prediction_listitems_yields_prediction_dicts(self):
        items = list(self.ac.GoogleProvider().get_prediction_listitems("test"))
        self.assertEqual(items, [
            {"label": "Test", "search_string": "Test"},
            {"label": "Test 2", "search_string": "Test 2"},
        ])

    def test_installed_addons_handles_malformed_jsonrpc_and_null_fields(self):
        for payload in (None, "{}", json.dumps({"result": None})):
            self.ac.xbmc.executeJSONRPC.return_value = payload
            self.assertEqual(self.ac.get_autocomplete_items("test", source="addons"), [])

        self.ac.xbmc.executeJSONRPC.return_value = json.dumps({
            "result": {"addons": [
                {"name": "My Test Addon", "type": None},
                {"name": "Testing", "type": "xbmc.python.pluginsource"},
                {"name": "Test", "type": "xbmc.python.pluginsource"},
                {"name": "Hidden Test", "type": "xbmc.python.module"},
            ]}
        })
        items = self.ac.get_autocomplete_items("test", source="addons")
        self.assertEqual([x["label"] for x in items], ["Test", "Testing", "My Test Addon"])

    def test_library_db_path_with_special_characters(self):
        special_dir = self.profile / "dir#1%20"
        special_dir.mkdir(parents=True)
        self.ac.xbmcvfs.translatePath.return_value = str(special_dir)
        with closing(sqlite3.connect(special_dir / "MyVideos131.db")) as db, db:
            db.execute("CREATE TABLE movie(c00)")
            db.execute("INSERT INTO movie VALUES ('Alpha Matrix')")
        items = self.ac.get_autocomplete_items("mat", source="library")
        self.assertEqual([x["label"] for x in items], ["Alpha Matrix"])


if __name__ == "__main__":
    unittest.main()
