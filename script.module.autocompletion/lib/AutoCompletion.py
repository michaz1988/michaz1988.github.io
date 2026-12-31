# -*- coding: utf8 -*-

# Copyright (C) 2015 - Philipp Temminghoff <phil65@kodi.tv>
# This program is Free Software see LICENSE file for details

from abc import ABC, abstractmethod
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import parse_qsl, quote_plus, urlencode
import hashlib
import json
import os
import re
import sqlite3

import requests
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

SCRIPT_ID = "script.module.autocompletion"
SCRIPT_ADDON = xbmcaddon.Addon(SCRIPT_ID)
try:
    SETTING = xbmcaddon.Addon("plugin.program.autocompletion").getSetting
except RuntimeError:
    SETTING = SCRIPT_ADDON.getSetting
ADDON_PATH = xbmcvfs.translatePath(SCRIPT_ADDON.getAddonInfo("path"))
ADDON_DATA_PATH = xbmcvfs.translatePath(SCRIPT_ADDON.getAddonInfo("profile"))


def get_autocomplete_items(search_str, limit=10, provider=None, source=None):
    """
    get dict list with autocomplete
    """
    if xbmc.getCondVisibility("System.HasHiddenInput"):
        return []

    if source in ("library", "addons"):
        key = source
    elif provider:
        key = provider.lower()
    elif xbmcgui.Window(10000).getProperty("AutoCompleteSource") == "library":
        key = "library"
    elif xbmc.getCondVisibility("Window.IsActive(addonbrowser)"):
        key = "addons"
    else:
        key = (SETTING("autocomplete_provider") or "").lower()

    factory = PROVIDERS.get(key, LocalDictProvider)
    return factory(limit=limit).get_predictions(search_str)


class BaseProvider(ABC):

    def __init__(self, limit=10):
        try:
            self.limit = max(0, int(limit))
        except (ValueError, TypeError):
            self.limit = 10
        self.language = SETTING("autocomplete_lang") or ""

    @abstractmethod
    def fetch_data(self, search_str):
        pass

    def get_predictions(self, search_str):
        if not self.limit or not search_str or not search_str.strip():
            return []
        items = []
        seen = set()
        for item in self.fetch_data(search_str):
            if not isinstance(item, str) or not item.strip():
                continue
            key = item.casefold()
            if key in seen:
                continue
            seen.add(key)
            items.append({"label": item, "search_string": item})
            if len(items) >= self.limit:
                break
        return items

    def get_prediction_listitems(self, search_str):
        yield from self.get_predictions(search_str)


class HttpProvider(BaseProvider):

    HEADERS = {'User-agent': 'Mozilla/5.0'}
    BASE_URL = ""
    FOLDER = None

    @abstractmethod
    def build_url(self, query):
        pass

    def fetch_data(self, search_str):
        url = self.build_url(quote_plus(search_str))
        result = get_JSON_response(url=self.BASE_URL.format(endpoint=url), headers=self.HEADERS, folder=self.FOLDER)
        return self.process_result(result)

    def process_result(self, result):
        if isinstance(result, list) and len(result) > 1 and isinstance(result[1], list):
            return result[1]
        return []


class GoogleProvider(HttpProvider):

    BASE_URL = "https://clients1.google.com/complete/{endpoint}"
    FOLDER = "Google"

    def build_url(self, query):
        return f"search?hl={self.language}&q={query}&client=firefox"


class YoutubeProvider(GoogleProvider):

    def build_url(self, query):
        return super().build_url(query) + "&ds=yt"


class BingProvider(HttpProvider):

    BASE_URL = "https://api.bing.com/osjson.aspx?{endpoint}"
    FOLDER = "Bing"
    # Bing answers short or unknown user agents with an empty HTTP 204.
    HEADERS = {
        "User-agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36"
    }

    def build_url(self, query):
        return f"query={query}"


class TmdbProvider(HttpProvider):

    BASE_URL = "https://www.themoviedb.org/search/multi?{endpoint}"
    FOLDER = "TMDB"
    HEADERS = None  # Use the default requests headers for TMDb.

    def build_url(self, query):
        return f"language={self.language}&query={query}"

    def process_result(self, result):
        if not isinstance(result, dict) or not isinstance(result.get("results"), list):
            return []
        out = []
        for item in result["results"]:
            if not isinstance(item, dict):
                continue
            media_type = item.get("media_type")
            if media_type == "movie":
                out.append(item.get("title"))
            elif media_type in ("tv", "person"):
                out.append(item.get("name"))
        return out


class LocalDictProvider(BaseProvider):

    def __init__(self, limit=10):
        super().__init__(limit)
        local = SETTING("autocomplete_lang_local")
        self.language = local if local in ("de", "en", "fr", "nl") else "en"

    def fetch_data(self, search_str):
        prefix, space, word = search_str.rpartition(" ")
        if not word:
            return
        needle = word.casefold()

        path = os.path.join(ADDON_PATH, "resources", "data", f"common_{self.language}.txt")
        try:
            with xbmcvfs.File(path) as f:
                lines = f.read().splitlines()
        except OSError:
            return
        # get_predictions removes duplicates and stops at the limit.
        for line in lines:
            if len(line) > 2 and line.casefold().startswith(needle):
                yield prefix + space + line


class InstalledAddonsProvider(BaseProvider):
    """
    Suggestions drawn from the names of the installed add-ons, used while searching
    in the add-on browser. Matches at the start of the name or of any word within it.
    """

    # internal add-on types that never show up in the add-on browser
    HIDDEN_TYPES = ("xbmc.python.module", "xbmc.python.library", "kodi.resource", "xbmc.addon.metadata")

    def fetch_data(self, search_str):
        needle = search_str.strip().casefold()
        if not needle:
            return []
        query = {
            "jsonrpc": "2.0", "id": 1, "method": "Addons.GetAddons",
            "params": {"installed": True, "enabled": "all", "properties": ["name"]},
        }
        try:
            response = json.loads(xbmc.executeJSONRPC(json.dumps(query)))
        except (ValueError, TypeError, RuntimeError):
            return []
        if not isinstance(response, dict):
            return []
        found = {}
        for addon in (response.get("result") or {}).get("addons") or []:
            if (addon.get("type") or "").startswith(self.HIDDEN_TYPES):
                continue
            name = (addon.get("name") or "").strip()
            key = name.casefold()
            if not name or key in found:
                continue
            normalized = " ".join(key.split())
            if key == needle:
                tier = 0
            elif key.startswith(needle):
                tier = 1
            elif f" {needle}" in normalized:
                tier = 2
            else:
                continue
            found[key] = (tier, key, name)
        return [entry[2] for entry in sorted(found.values())]


class LocalLibraryProvider(BaseProvider):
    """
    Suggestions drawn from the local video and music library only:
    titles, performers (actors, directors, artists), albums and songs.
    Matches at the start of the title or of any word within it.
    """

    # (script.globalsearch category setting, database prefix, table, column, extra condition);
    # a source is only used while its category is enabled in Global Search, so
    # suggestions never offer something that search would not find.
    # Order is the tie-break between sources.
    SOURCES = (
        ("movies", "MyVideos", "movie", "c00", ""),
        ("tvshows", "MyVideos", "tvshow", "c00", ""),
        ("actors", "MyVideos", "actor", "name",
         "actor_id IN (SELECT actor_id FROM actor_link WHERE media_type = 'movie')"),
        ("tvactors", "MyVideos", "actor", "name",
         "actor_id IN (SELECT actor_id FROM actor_link WHERE media_type = 'tvshow')"),
        ("directors", "MyVideos", "actor", "name",
         "actor_id IN (SELECT actor_id FROM director_link WHERE media_type = 'movie')"),
        ("musicvideos", "MyVideos", "musicvideo", "c00", ""),
        ("artists", "MyMusic", "artist", "strArtist", ""),
        ("albums", "MyMusic", "album", "strAlbum", ""),
        ("songs", "MyMusic", "song", "strTitle", ""),
        ("episodes", "MyVideos", "episode", "c00", ""),
    )
    ROW_LIMIT = 30

    @staticmethod
    def _db_path(prefix):
        folder = xbmcvfs.translatePath("special://database")
        versions = [
            int(match.group(1))
            for match in (re.fullmatch(prefix + r"(\d+)\.db", name) for name in os.listdir(folder))
            if match
        ]
        return os.path.join(folder, f"{prefix}{max(versions)}.db") if versions else None

    @staticmethod
    def _category_enabled(globalsearch, category):
        if globalsearch is None:
            return True
        try:
            return globalsearch.getSettingBool(category)
        except Exception:
            return True

    def fetch_data(self, search_str):
        text = search_str.strip()
        if not text:
            return []
        needle = text.casefold()
        try:
            globalsearch = xbmcaddon.Addon("script.globalsearch")
        except Exception:
            globalsearch = None
        row_limit = max(self.ROW_LIMIT, self.limit)
        connections = {}
        found = {}
        try:
            for rank, (category, db_prefix, table, column, condition) in enumerate(self.SOURCES):
                if not self._category_enabled(globalsearch, category):
                    continue
                if db_prefix not in connections:
                    connections[db_prefix] = None
                    try:
                        path = self._db_path(db_prefix)
                        if path:
                            con = sqlite3.connect(f"{Path(path).as_uri()}?mode=ro", uri=True, timeout=1)
                            connections[db_prefix] = con
                            # SQLite's built-in LIKE only folds ASCII characters.
                            con.create_function("fold", 1, lambda value: str(value or "").casefold())
                    except (OSError, sqlite3.Error):
                        log("could not open %s database" % db_prefix)
                con = connections[db_prefix]
                if not con:
                    continue
                query = (
                    f"SELECT {column} FROM {table} "
                    f"WHERE instr(' ' || fold({column}), ' ' || ?1) > 0 "
                    + (f"AND {condition} " if condition else "")
                    + f"ORDER BY instr(fold({column}), ?1) != 1, {column} LIMIT ?2"
                )
                try:
                    rows = con.execute(query, (needle, row_limit)).fetchall()
                except sqlite3.Error as e:
                    log("query on %s failed: %s" % (table, e))
                    continue
                for (label,) in rows:
                    label = (label or "").strip()
                    key = label.casefold()
                    if label and key not in found:
                        # exact match, then whole-title prefix, then word-start matches
                        tier = 0 if key == needle else 1 if key.startswith(needle) else 2
                        found[key] = (tier, rank, key, label)
        finally:
            for con in connections.values():
                if con:
                    con.close()
        return [entry[3] for entry in sorted(found.values())]


PROVIDERS = {
    "library": LocalLibraryProvider,
    "addons": InstalledAddonsProvider,
    "youtube": YoutubeProvider,
    "google": GoogleProvider,
    "bing": BingProvider,
    "tmdb": TmdbProvider,
}


CACHE_TIMEOUT = 0.1
DEFAULT_CACHE_MB = 50


def _cache_limit():
    try:
        size = int(SETTING("autocomplete_cache_mb"))
    except (TypeError, ValueError, RuntimeError):
        size = DEFAULT_CACHE_MB
    return max(1, min(size, 1024)) * 1024 * 1024


def _normalized_url(url):
    # Fold decoded search text, keeping literal +, &, language and provider options distinct.
    base, separator, query = url.partition("?")
    if not separator:
        return url.casefold()
    fields = parse_qsl(query, keep_blank_values=True)
    return base + "?" + urlencode([
        (name, value.casefold() if name in ("q", "query") else value)
        for name, value in fields
    ])


def _cache_key(url, folder):
    return hashlib.sha256(f"{folder or ''}\0{url}".encode("utf-8")).digest()


def _prepare_cache(db):
    if db.execute("PRAGMA user_version").fetchone()[0]:
        return

    # FULL returns free pages to the filesystem at commit. Existing databases
    # need one rebuild to enable it, before starting the schema transaction.
    db.execute("PRAGMA auto_vacuum = FULL")
    if db.execute("PRAGMA auto_vacuum").fetchone()[0] != 1:
        db.execute("VACUUM")

    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("PRAGMA user_version").fetchone()[0]:
            return
        legacy = db.execute("PRAGMA table_info(responses)").fetchall()
        if legacy:
            db.execute("ALTER TABLE responses RENAME TO old_responses")
        db.execute(
            "CREATE TABLE responses (cache_key BLOB PRIMARY KEY, "
            "last_used INTEGER NOT NULL, response TEXT NOT NULL)"
        )
        if legacy:
            # Preserve the 2.1.6 entries, initially ranked by insertion time.
            db.execute(
                "INSERT INTO responses SELECT cache_key, CAST(saved_at AS INTEGER), "
                "response FROM old_responses ORDER BY saved_at"
            )
            db.execute("DROP TABLE old_responses")
        db.execute("CREATE INDEX responses_usage ON responses(last_used)")
        db.execute("PRAGMA user_version = 1")


def _trim_cache(db, limit):
    page_size = db.execute("PRAGMA page_size").fetchone()[0]

    def used_bytes():
        pages = db.execute("PRAGMA page_count").fetchone()[0]
        free = db.execute("PRAGMA freelist_count").fetchone()[0]
        return (pages - free) * page_size

    if used_bytes() < limit:
        return

    # Leave headroom so the next typed character need not trigger another trim.
    count = db.execute("SELECT COUNT(*) FROM responses").fetchone()[0]
    while count and used_bytes() > limit * 9 // 10:
        batch = max(1, count // 10)
        db.execute(
            "DELETE FROM responses WHERE rowid IN ("
            "SELECT rowid FROM responses ORDER BY last_used, rowid LIMIT ?)", (batch,)
        )
        count -= batch


@contextmanager
def _open_cache(path):
    try:
        with closing(sqlite3.connect(path, timeout=CACHE_TIMEOUT)) as db:
            _prepare_cache(db)
            yield db
    except sqlite3.DatabaseError as e:
        # Subclasses such as OperationalError cover locks and other temporary
        # problems; the plain class means the file itself is damaged.
        if type(e) is sqlite3.DatabaseError:
            log("Removing damaged suggestion cache")
            for name in (path, path + "-journal"):
                if os.path.exists(name):
                    os.remove(name)
        raise


def _read_cache(path, key, limit):
    if not os.path.isfile(path):
        return None
    cached = None
    try:
        with _open_cache(path) as db:
            row = db.execute("SELECT response FROM responses WHERE cache_key = ?", (key,)).fetchone()
            with db:
                if row:
                    cached = json.loads(row[0])
                    db.execute(
                        "UPDATE responses SET last_used = (SELECT COALESCE(MAX(last_used), 0) + 1 FROM responses) "
                        "WHERE cache_key = ?", (key,)
                    )
                # Also apply a reduced limit on hits and when the network is down.
                _trim_cache(db, limit)
    except (sqlite3.Error, OSError, TypeError, ValueError):
        log("Could not read or maintain cached suggestions")
    return cached


def _write_cache(path, key, response, limit):
    # A single oversized response should not evict the entire cache.
    if len(response.encode("utf-8")) > limit * 9 // 10:
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with _open_cache(path) as db:
            with db:
                db.execute(
                    "INSERT OR REPLACE INTO responses (cache_key, last_used, response) "
                    "SELECT ?, COALESCE(MAX(last_used), 0) + 1, ? FROM responses",
                    (key, response),
                )
                _trim_cache(db, limit)
    except (sqlite3.Error, OSError):
        log("Could not cache suggestions")


def get_JSON_response(url, folder=None, headers=None):
    """Share cached responses across spellings without modifying displayed titles."""
    path = os.path.join(ADDON_DATA_PATH, "autocomplete.db")
    key = _cache_key(_normalized_url(url), folder)
    limit = _cache_limit()
    cached = _read_cache(path, key, limit)
    if cached is not None:
        return cached

    # Never hold a SQLite connection or transaction during a network request.
    response = get_http(url, headers)
    try:
        results = json.loads(response)
    except (ValueError, TypeError):
        return []

    _write_cache(path, key, response, limit)
    return results


def get_http(url, headers=None):
    """Keep keyboard lookups short and avoid logging the user's input."""
    if xbmc.Monitor().abortRequested():
        return None
    try:
        response = requests.get(url, headers=headers, timeout=(2, 3))
        if response.ok:
            return response.text
        log(f"Suggestion request failed (HTTP {response.status_code})")
    except requests.exceptions.RequestException:
        log("Suggestion request failed")
    return None


def log(txt):
    xbmc.log(f"{SCRIPT_ID}: {txt}", level=xbmc.LOGDEBUG)
