# -*- coding: utf-8 -*-
import xbmcgui, xbmcaddon, sys, xbmc, os, time, json, xbmcplugin, requests, re, uuid, unicodedata
# Viele Namen hier nutzen erst die anderen Module (from vavoo.utils import *).
import urllib3, base64, random, xbmcvfs
try:
	import resolveurl
except Exception:
	resolveurl = None
import sqlite3, threading
from datetime import datetime
from hashlib import md5, sha1
from dateutil.parser import parse
from traceback import format_exc
from zlib import compress, decompress
from xbmcgui import ListItem, Dialog, DialogProgress, Window
from urllib.parse import urlencode, urlparse, parse_qsl, quote_plus, urlsplit, quote, urljoin
from concurrent.futures import ThreadPoolExecutor, as_completed
try:
	from infotagger.listitem import ListItemInfoTag
	tagger = True
except Exception:
	tagger = False

def translatePath(*args):
	return xbmcvfs.translatePath(*args)

def exists(*args):
	return os.path.exists(translatePath(*args))

addon = xbmcaddon.Addon("plugin.video.vavooto")
addonInfo = addon.getAddonInfo

def L(string_id):
	return addon.getLocalizedString(string_id)

addonID = "plugin.video.vavooto"
addonpath = translatePath(addonInfo('path'))
lib_path = os.path.join(addonpath, "resources", "lib")
if os.path.exists(lib_path) and lib_path not in sys.path:
	sys.path.insert(0, lib_path)
addonprofile = translatePath(addonInfo('profile'))
addonpath = translatePath(addonInfo('path'))
if not os.path.isdir(addonprofile): os.makedirs(addonprofile)
cachepath = os.path.join(addonprofile, "cache")  # alter Datei-Cache, wird nach cache.db uebernommen
cachedb = os.path.join(addonprofile, "cache.db")
home = Window(10000)
session = requests.Session()
progress = DialogProgress()
dialog = Dialog()
monitor = xbmc.Monitor()
player = xbmc.Player
getInfoLabel = xbmc.getInfoLabel
getSetting = addon.getSetting
setSetting = addon.setSetting
openSettings = addon.openSettings
execute = xbmc.executebuiltin
getCondV = xbmc.getCondVisibility

BROWSER_UA  = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
               "AppleWebKit/537.36 (KHTML, like Gecko) "
               "Chrome/124.0.0.0 Safari/537.36")
_headers = {"accept": "*/*", "user-agent": BROWSER_UA, "Accept-Encoding": "gzip, deflate", "Connection": "close"}
_backup_headers = {
    "user-agent": "okhttp/4.11.0",
    "accept": "application/json",
    "content-type": "application/json; charset=utf-8",
    "accept-encoding": "gzip",
}

def _build_payload():
    uid = str(uuid.uuid4())
    ts  = int(time.time() * 1000)
    return {
        "reason": "app-focus", "locale": "en", "theme": "dark",
        "metadata": {
            "device":  {"type": "desktop", "uniqueId": uid},
            "os":      {"name": "win32", "version": "Windows 10 Pro",
                        "abis": ["x64"], "host": "Lenovo"},
            "app":     {"platform": "electron"},
            "version": {"package": "net.vypn.app", "binary": "3.1.0", "js": "3.1.0"},
        },
        "appFocusTime": 0, "playerActive": False, "playDuration": 0,
        "devMode": False, "hasAddon": True, "castConnected": False,
        "package": "net.vypn.app", "version": "3.1.0", "process": "app",
        "firstAppStart": ts, "lastAppStart": ts, "ipLocation": None,
        "adblockEnabled": True,
        "proxy": {"supported": ["ss"], "engine": "Mu",
                  "enabled": False, "autoServer": True},
        "iap": {"supported": False},
    }

def _build_backup_payload():
    uid = str(uuid.uuid4())
    return {
        "reason": "boot", "locale": "de", "theme": "dark",
        "metadata": {
            "device": {
                "type": "Handset", "brand": "Xiaomi", "model": "2506BPN68G",
                "name": "Xiaomi 15T Pro", "uniqueId": uid,
            },
            "os": {
                "name": "android", "version": "17",
                "abis": ["arm64-v8a"], "host": "android",
            },
            "app": {
                "platform": "android", "version": "1.6.1", "buildId": "103230000",
                "engine": "hbc85",
                "signatures": ["400c20d15a1de7e28a70cfae3e104b5097d5913b9cf30fca6cecff3818930c51"],
                "installer": "com.android.vending",
            },
            "version": {"package": "net.vypn.app", "binary": "1.6.1", "js": "1.6.1"},
            "platform": {
                "isAndroid": True, "isIOS": False, "isTV": False,
                "isWeb": False, "isMobile": True, "isWebTV": False,
                "isElectron": False, "isDesktop": False,
            },
        },
        "appFocusTime": 341, "playerActive": False, "playDuration": 0,
        "devMode": False, "hasAddon": False, "castConnected": False,
        "package": "net.vypn.app", "version": "1.6.1", "process": "app",
        "firstAppStart": 0, "lastAppStart": 0, "ipLocation": None,
        "adblockEnabled": True, "migrationApplied": False,
        "migrationTargetInstalled": False,
        "proxy": {
            "supported": ["ss", "openvpn"], "engine": "ShadowsocksEngine",
            "ssVersion": 1, "enabled": False, "autoServer": True, "id": None,
        },
        "iap": {"supported": False},
    }

def request(method, url, retries=2, timeout=15, **kwargs):
	kwargs.setdefault("timeout", timeout)
	for attempt in range(retries + 1):
		try:
			return session.request(method, url, **kwargs)
		except requests.RequestException:
			if attempt >= retries:
				raise
			monitor.waitForAbort(min(2 ** attempt, 4))

def request_json(method, url, retries=2, timeout=15, **kwargs):
	response = request(method, url, retries=retries, timeout=timeout, **kwargs)
	response.raise_for_status()
	return response.json()

# Cache-Tuning
META_CACHE_HOURS = 24            # TMDb-Metadaten (vorher 75600 h = ~8,6 Jahre)
CACHE_PROP_MAX = 64 * 1024       # groessere Werte nur in der DB, nicht als Fenster-Property
CACHE_COMPRESS_MIN = 1024        # kleinere Werte lohnen keine Kompression
DEFAULT_CACHE_MB = 50            # Groessenlimit, falls die Einstellung fehlt
_ACCESS_UPDATE_INTERVAL = 3600   # last_access hoechstens einmal pro Stunde schreiben

def _cache_limit():
	"""Eingestellte Maximalgroesse der Cache-Datenbank in Bytes."""
	try: size = int(float(addon.getSetting("cache_mb")))
	except (TypeError, ValueError): size = DEFAULT_CACHE_MB
	return max(10, min(size, 1000)) * 1024 * 1024

def _cache_text(raw_data):
	"""DB-Wert (zlib-BLOB oder Text) -> JSON-Text."""
	if isinstance(raw_data, (bytes, bytearray, memoryview)):
		raw_data = bytes(raw_data)
		try:
			raw_data = decompress(raw_data)
		except Exception:
			pass
		return raw_data.decode("utf-8", "ignore")
	return raw_data

def _decode_cache_bytes(raw_data):
	return json.loads(_cache_text(raw_data))

def _set_cache_property(path, expires, text):
	"""Fenster-Property nur fuer kleine Werte; der JSON-Text wird nicht neu kodiert."""
	if len(text) > CACHE_PROP_MAX:
		home.clearProperty(path)
		return
	home.setProperty(path, '{"sigValidUntil": %s, "value": %s}' % ("false" if expires is None else int(expires), text))

_db_local = threading.local()

def _db():
	"""SQLite-Verbindung pro Thread (ThreadPoolExecutor nutzt den Cache parallel)."""
	con = getattr(_db_local, "con", None)
	if con is None:
		con = sqlite3.connect(cachedb, timeout=15, isolation_level=None)
		try:
			# Vor WAL setzen: wirkt nur bei neuer Datenbank, bestehende stellt clear(auto=True) um
			con.execute("PRAGMA auto_vacuum=FULL")
			con.execute("PRAGMA journal_mode=WAL")
			con.execute("PRAGMA synchronous=NORMAL")
		except sqlite3.Error:
			pass
		con.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, expires INTEGER, value BLOB, last_access INTEGER NOT NULL DEFAULT 0)")
		cols = [r[1] for r in con.execute("PRAGMA table_info(cache)")]
		if "last_access" not in cols:
			try:
				con.execute("ALTER TABLE cache ADD COLUMN last_access INTEGER NOT NULL DEFAULT 0")
			except sqlite3.OperationalError:
				pass  # parallel von einem anderen Aufruf angelegt
		_db_local.con = con
	return con

def _db_write(key, expires, payload):
	_db().execute("INSERT OR REPLACE INTO cache (key, expires, value, last_access) VALUES (?, ?, ?, ?)", (key, expires, payload, int(time.time())))

def _trim_cache(keep=None):
	"""Ab der eingestellten Groesse die am laengsten ungenutzten Eintraege loeschen.

	Eintraege ohne Ablaufdatum (Suchverlauf, Gruppen, Portal/MAC) und der gerade
	geschriebene Schluessel (keep) bleiben immer erhalten.
	"""
	con = _db()
	page_size = con.execute("PRAGMA page_size").fetchone()[0]

	def used_bytes():
		pages = con.execute("PRAGMA page_count").fetchone()[0]
		return (pages - con.execute("PRAGMA freelist_count").fetchone()[0]) * page_size

	limit = _cache_limit()
	used = used_bytes()
	if used < limit: return
	target = limit * 9 // 10  # Reserve, damit nicht jeder Schreibvorgang erneut aufraeumt
	rows = con.execute("SELECT key, LENGTH(CAST(value AS BLOB)) FROM cache WHERE expires IS NOT NULL AND key IS NOT ? "
		"ORDER BY last_access, rowid", (keep,)).fetchall()
	# Verwaltungsaufwand der Datenbankseiten anteilig einrechnen, sonst fliegt zu viel raus
	payload = con.execute("SELECT SUM(LENGTH(CAST(value AS BLOB))) FROM cache").fetchone()[0]
	overhead = max(1.0, used / payload) if payload else 1.0
	pos = 0
	while pos < len(rows) and used > target:
		batch, freed = [], 0
		while pos < len(rows) and freed < used - target:
			batch.append((rows[pos][0],))
			freed += (rows[pos][1] or 0) * overhead
			pos += 1
		con.execute("BEGIN IMMEDIATE")
		try:
			con.executemany("DELETE FROM cache WHERE key = ?", batch)
			con.execute("COMMIT")
		except Exception:
			con.execute("ROLLBACK")
			raise
		for (key,) in batch:
			home.clearProperty(key)
		used = used_bytes()

def _encode_cache_text(text):
	if len(text) >= CACHE_COMPRESS_MIN and addon.getSetting("comp") == "true":
		return sqlite3.Binary(compress(text.encode(), 1))
	return text

def _encode_cache_value(value):
	return _encode_cache_text(json.dumps(value))

def _migrate_file_cache():
	"""Einmalig: alte JSON-Dateien aus profile/cache in die Datenbank uebernehmen."""
	if not os.path.isdir(cachepath): return
	now = int(time.time())
	for path in os.listdir(cachepath):
		file_path = os.path.join(cachepath, path)
		try:
			with open(file_path, "rb") as cache_file:
				r = _decode_cache_bytes(cache_file.read())
			valid = r.get("sigValidUntil", 0)
			if valid is False or valid > now:
				_db_write(path, None if valid is False else int(valid), _encode_cache_value(r.get("value")))
		except Exception:
			pass
		try: os.remove(file_path)
		except Exception: pass
	try: os.rmdir(cachepath)
	except Exception: pass

try:
	_migrate_file_cache()
except Exception:
	xbmc.log(format_exc(), xbmc.LOGERROR)

def clear(auto=False):
	try:
		con = _db()
		if auto:
			_trim_cache()  # greift auch, wenn das Limit verkleinert wurde
			if con.execute("PRAGMA auto_vacuum").fetchone()[0] != 1:
				# Einmalig: danach schrumpft die Datei beim Loeschen von selbst
				try:
					con.execute("PRAGMA auto_vacuum=FULL")
					con.execute("VACUUM")
				except sqlite3.Error: pass  # Datenbank belegt: naechster Durchlauf
			return
		keys = [k for (k,) in con.execute("SELECT key FROM cache")]
		con.execute("DELETE FROM cache")
		try: con.execute("VACUUM")
		except sqlite3.Error: pass
		for key in keys:
			home.clearProperty(key)
	except Exception:
		xbmc.log(format_exc(), xbmc.LOGERROR)

try:
	_last_auto_clear = float(home.getProperty("%s.auto_clear_ts" % addonID) or 0)
except (TypeError, ValueError):
	_last_auto_clear = 0
# Groessenlimit unabhaengig von Schreibvorgaengen hoechstens alle 10 Minuten pruefen.
if time.time() - _last_auto_clear > 600:
	home.setProperty("%s.auto_clear_ts" % addonID, str(time.time()))
	clear(auto=True)

_AUTH_SIGNATURE_PROPERTY = "%s.auth_signature" % addonID
_AUTH_SIGNATURE_SAFETY_MS = 30000
# Beide Ping-Server liefern dasselbe signierte Token. www.vavoo.tv prueft beim
# Android-Profil aber den App-Signatur-Hash und liefert fuer die VYPN-Signatur
# "app.ok": false; deshalb bekommt es nur das Desktop-Profil (Electron wird
# serverseitig nicht gegen die Signatur geprueft) als Ausweichziel.
_PING_URL = "https://www.vypn.net/api/app/ping"
_PING_URL_FALLBACK = "https://www.vavoo.tv/api/app/ping"
# Hartes Gesamt-Zeitbudget ueber ALLE Signatur-Versuche (beide Profile zusammen).
# Ohne das kann ein totes Netz die Funktion minutenlang blockieren
# (5 Versuche x request(retries=3) x 15s Timeout x 2 Profile).
_AUTH_SIGNATURE_TOTAL_BUDGET = 25

def _decode_auth_signature(signature):
	if not isinstance(signature, str) or not signature:
		return None
	try:
		encoded = signature.encode("ascii")
		encoded += b"=" * (-len(encoded) % 4)
		envelope = json.loads(base64.urlsafe_b64decode(encoded).decode("utf-8"))
		if not isinstance(envelope, dict) or not envelope.get("signature"):
			return None
		payload = envelope.get("data")
		if isinstance(payload, str):
			payload = json.loads(payload)
		return payload if isinstance(payload, dict) else None
	except Exception:
		return None

def _auth_signature_valid_until(signature):
	payload = _decode_auth_signature(signature)
	if not payload or not isinstance(payload.get("app"), dict) or payload["app"].get("ok") is not True:
		return None
	try:
		valid_until = int(payload.get("validUntil"))
	except (TypeError, ValueError):
		return None
	# Aktuelle Signaturen verwenden Millisekunden; Sekunden werden ebenfalls
	# akzeptiert, falls der Dienst das Format einmal umstellt.
	if valid_until < 100000000000:
		valid_until *= 1000
	if valid_until <= int(time.time() * 1000) + _AUTH_SIGNATURE_SAFETY_MS:
		return None
	return valid_until

def _request_auth_signature(payload_builder, headers, source, deadline, urls):
	attempt = 0
	while True:
		remaining = deadline - time.time()
		if remaining < 3:
			log(L(30715) % (source, attempt))
			return None, None
		attempt += 1
		url = urls[(attempt - 1) % len(urls)]
		try:
			req = request_json(
				"POST",
				url,
				json=payload_builder(),
				headers=headers,
				timeout=min(15, max(4, int(remaining))),
				retries=1,
				verify=False,
			)
			signature = req.get("sig") or req.get("addonSig") or req.get("mhub") or req.get("signature") or req.get("mediahubmxSignature") or req.get("mediahubmx-signature")
			valid_until = _auth_signature_valid_until(signature)
			if valid_until:
				log("Received valid MediaHubMX signature from %s, valid for %s seconds" % (source, int((valid_until - time.time() * 1000) / 1000)))
				return signature, valid_until
			log(L(30716) % (source, attempt))
		except Exception:
			log(L(30717) % (source, attempt, repr(sys.exc_info()[1])[:150]))

def getAuthSignature():
	cached_signature = home.getProperty(_AUTH_SIGNATURE_PROPERTY)
	valid_until = _auth_signature_valid_until(cached_signature)
	if valid_until:
		log("Using valid MediaHubMX signature from memory, valid for %s seconds" % int((valid_until - time.time() * 1000) / 1000))
		return cached_signature
	if cached_signature:
		home.clearProperty(_AUTH_SIGNATURE_PROPERTY)
	deadline = time.time() + _AUTH_SIGNATURE_TOTAL_BUDGET
	for payload_builder, headers, source, urls in (
		(_build_payload, _headers, "desktop profile", (_PING_URL, _PING_URL_FALLBACK)),
		(_build_backup_payload, _backup_headers, "Android backup profile", (_PING_URL,)),
	):
		if time.time() >= deadline:
			break
		signature, valid_until = _request_auth_signature(payload_builder, headers, source, deadline, urls)
		if signature:
			home.setProperty(_AUTH_SIGNATURE_PROPERTY, signature)
			return signature
	return None

def append_headers(headers):
	return '|%s' % '&'.join(['%s=%s' % (key, quote_plus(headers[key])) for key in headers])

MHUB_GEIL_ENDPOINTS = ("https://geil.to", "https://www.geil.to", "https://geil.app", "https://geil.win")
MHUB_TMDB_URL = "https://www.mhub.mx/tmdb"
_MHUB_BASE_PROPERTY = "%s.mhub_geil_base" % addonID
_MHUB_DISCOVERED_PROPERTY = "%s.mhub_geil_endpoints" % addonID

def _get_geil_endpoints(refresh=False):
	"""Liefert deduplizierte Basis-URLs fuer die geil.to-Mirror-Endpunkte."""
	candidates = []
	def _add(url):
		if not isinstance(url, str):
			return
		clean = url.strip().rstrip("/")
		if clean.startswith(("http://", "https://")) and clean not in candidates:
			candidates.append(clean)

	_add(home.getProperty(_MHUB_BASE_PROPERTY))
	raw_disc = home.getProperty(_MHUB_DISCOVERED_PROPERTY)
	if raw_disc:
		try:
			for u in json.loads(raw_disc):
				_add(u)
		except Exception:
			pass
	for u in MHUB_GEIL_ENDPOINTS:
		_add(u)

	if refresh:
		discovered = []
		try:
			r = request("GET", "https://vavoo.to/", allow_redirects=False, timeout=6, retries=0, verify=False)
			try:
				loc = r.headers.get("Location") or r.headers.get("location")
				if loc:
					p = urlparse(loc)
					if p.scheme and p.netloc:
						discovered.append("%s://%s" % (p.scheme, p.netloc))
			finally:
				r.close()
		except Exception:
			pass

		for base in list(discovered) + list(candidates):
			try:
				r = request("GET", "%s/mhub-site.json" % base, headers={"User-Agent": "okhttp/4.11.0", "Accept": "application/json"}, timeout=6, retries=0, verify=False)
				try:
					if r.ok:
						info = r.json()
						if isinstance(info, dict) and isinstance(info.get("endpoints"), list):
							for ep in info["endpoints"]:
								if isinstance(ep, str) and ep.strip():
									discovered.append(ep.strip().rstrip("/"))
							break
				finally:
					r.close()
			except Exception:
				pass

		if discovered:
			merged = []
			for u in discovered + candidates:
				clean = u.strip().rstrip("/")
				if clean.startswith(("http://", "https://")) and clean not in merged:
					merged.append(clean)
			try:
				home.setProperty(_MHUB_DISCOVERED_PROPERTY, json.dumps(merged))
			except Exception:
				pass
			return merged
	return candidates

def _mhub_headers():
	headers = {
		"User-Agent": "okhttp/4.11.0",
		"Accept": "application/json",
		"Accept-Encoding": "gzip",
		"Cache-Control": "no-cache, no-store",
		"Pragma": "no-cache",
	}
	sig = getAuthSignature()
	if sig:
		headers["mediahubmx-signature"] = sig
	return headers

def _mhub_build_params(params=None):
	out = {"language": "de", "region": "DE"}
	if isinstance(params, dict):
		for k, v in params.items():
			if v is None or v == "":
				continue
			if k == "filter" and isinstance(v, dict):
				for fk, fv in v.items():
					if fv is not None and fv != "":
						out["filter[%s]" % fk] = fv
			else:
				out[k] = v
	return out

def _mhub_execute_addon_get(addon_url, path, params=None, headers=None, timeout=10, retries=1):
	"""Fuehrt einen MediaHubMX-v2-GET inkl. optionaler clientFetch-Kette auf demselben Host aus."""
	base = addon_url.rstrip("/")
	url = "%s/%s" % (base, path.lstrip("/"))
	req_headers = headers or _mhub_headers()
	resp = request("GET", url, params=_mhub_build_params(params), headers=req_headers, timeout=timeout, retries=retries, verify=False)
	try:
		if resp.status_code in (204, 404):
			return None
		resp.raise_for_status()
		data = resp.json()
	finally:
		resp.close()

	hops = 0
	while isinstance(data, dict) and isinstance(data.get("clientFetch"), dict) and hops < 32:
		hops += 1
		cf = data["clientFetch"]
		cf_url = cf.get("url")
		if not cf_url:
			return None
		cf_method = (cf.get("method") or "GET").upper()
		raw_cf_headers = cf.get("headers") or {}
		cf_headers = {"Cache-Control": "no-cache, no-store", "Pragma": "no-cache"}
		if isinstance(raw_cf_headers, dict):
			for hk, hv in raw_cf_headers.items():
				cf_headers[hk] = hv[0] if isinstance(hv, (list, tuple)) else hv
		cf_body = cf.get("body")
		if isinstance(cf_body, str) and cf.get("encoding") == "base64":
			cf_body = base64.b64decode(cf_body)
		allow_redirects = (cf.get("redirect") or "follow") == "follow"

		# Wie _mhubFetch der APK (credentials: "omit"): isolierter Request ohne geteilten Cookie-Jar
		cf_resp = requests.request(
			cf_method,
			cf_url,
			headers=cf_headers,
			data=cf_body,
			allow_redirects=allow_redirects,
			timeout=timeout,
			verify=False,
		)
		try:
			ctype = (cf_resp.headers.get("Content-Type") or "").lower()
			if any(t in ctype for t in ("text/", "json", "xml", "javascript")):
				body_val = cf_resp.text
				encoding = "utf-8"
			else:
				body_val = base64.b64encode(cf_resp.content).decode("ascii")
				encoding = "base64"
			cf_payload = {
				"id": cf.get("id"),
				"status": cf_resp.status_code,
				"url": cf_resp.url or cf_url,
				"headers": {k.lower(): v for k, v in cf_resp.headers.items()},
				"body": body_val,
				"encoding": encoding,
			}
		finally:
			cf_resp.close()

		post_headers = dict(req_headers)
		post_headers["Content-Type"] = "application/json; charset=utf-8"
		r_next = request(
			"POST",
			"%s/client-fetch" % base,
			json=cf_payload,
			headers=post_headers,
			timeout=timeout,
			retries=0,
			verify=False,
		)
		try:
			if r_next.status_code in (204, 404) or not r_next.ok:
				return None
			data = r_next.json()
		finally:
			r_next.close()

	return data

def mhub_geil_get(subaddon, path, params=None, timeout=10, retries=1):
	"""Fragt einen Sub-Addon-Endpunkt auf dem ersten funktionierenden geil.to-Mirror ab."""
	hdrs = _mhub_headers()
	tried = []
	last_exc = None

	def _try_bases(bases):
		nonlocal last_exc
		for base in bases:
			if base in tried:
				continue
			tried.append(base)
			addon_url = "%s/%s" % (base, subaddon.strip("/")) if subaddon else base
			try:
				res = _mhub_execute_addon_get(addon_url, path, params=params, headers=hdrs, timeout=timeout, retries=retries)
				home.setProperty(_MHUB_BASE_PROPERTY, base)
				return True, res
			except requests.RequestException as exc:
				last_exc = exc
				log(L(30718) % (addon_url, path, repr(exc)[:150]))
		return False, None

	ok_res, val = _try_bases(_get_geil_endpoints(refresh=False))
	if ok_res:
		return val
	ok_res, val = _try_bases(_get_geil_endpoints(refresh=True))
	if ok_res:
		return val
	if last_exc is not None:
		raise last_exc
	return None

def mhub_tmdb_get(path, params=None, timeout=10, retries=1):
	return _mhub_execute_addon_get(MHUB_TMDB_URL, path, params=params, headers=_mhub_headers(), timeout=timeout, retries=retries)

DEFAULT_VOD_URL_PATTERNS = (
	"*//dood.yt/*", "*//dood.to/*", "*//dood.la/*", "*//dood.li/*", "*//dood.pm/*",
	"*//dood.re/*", "*//dood.so/*", "*//dood.watch/*", "*//dood.wf/*", "*//dood.work/*",
	"*//doods.pro/*", "*//doodstream.com/*", "*//dooodster.com/*", "*//ds2video.com/*",
	"*//doply.net/*", "*//vide0.net/*", "*//d000d.com/*", "*//vidply.com/*",
	"*//myvidplay.com/*", "*//playmogo.com/*", "*//myplyvid.com/*", "*//filemoon.to/*",
	"*//filemoon.sx/*", "*//mixdrop*.*/*", "*//mdy48tn97.com/*", "*//md3b0j6hj.com/*",
	"*//m1xdrop.net/*", "*//miixdrop.net/*", "*//supervideo.cc/*", "*//supervideo.tv/*",
	"*//veev.to/*", "*//poophq.com/*", "*//doods.to/*", "*//vidsonic.net/*", "*//voe.sx/*",
)

def mhub_pattern_match(pattern, url):
	"""Wildcard-Vergleich wie mA() in der APK ('*' passt auf beliebige Zeichen)."""
	if not pattern or not url:
		return False
	regex = "^" + ".*".join(re.escape(p) for p in str(pattern).split("*")) + "$"
	return bool(re.match(regex, str(url), re.I))

_vod_url_patterns = None

def get_vod_url_patterns():
	"""urlPatterns des geil-vod-Addons (6 h Cache, Fallback auf DEFAULT_VOD_URL_PATTERNS)."""
	global _vod_url_patterns
	if _vod_url_patterns is not None:
		return _vod_url_patterns
	cacheOk, patterns = get_cache("vod_urlpatterns")
	if not cacheOk or not isinstance(patterns, list) or not patterns:
		patterns = None
		try:
			manifest = mhub_geil_get("vod", "/mhub-addon.json", timeout=6, retries=0)
			if isinstance(manifest, dict) and isinstance(manifest.get("urlPatterns"), list):
				patterns = [p for p in manifest["urlPatterns"] if isinstance(p, str) and p]
		except Exception:
			log(L(30719) % format_exc())
		if patterns:
			set_cache("vod_urlpatterns", patterns, 6)
		else:
			patterns = list(DEFAULT_VOD_URL_PATTERNS)
	_vod_url_patterns = patterns
	return patterns

def vod_can_resolve(url):
	"""True, wenn der APK-/MediaHub-Resolver (geil.to/vod) den Hoster-Link unterstuetzt."""
	if not url:
		return False
	return any(mhub_pattern_match(p, url) for p in get_vod_url_patterns())

def is_vavoo_live_link(link):
	if not isinstance(link, str):
		return False
	low = link.lower()
	return any(k in low for k in ("vavoo", "/live/play/", "geil.to", "geil.app", "geil.win"))

def normalize_vavoo_live_url(link):
	if not isinstance(link, str):
		return link
	m = re.match(r"^https?://[^/]*vavoo\.to/live2/play\d*/(\d+)(?:\.[A-Za-z0-9]+)?$", link.strip(), re.I)
	if m:
		return "https://geil.to/live/play/%s" % m.group(1)
	return link

def resolve_vavoo_live(link, timeout=10, retries=1):
	"""Loest eine VAVOO/geil.to Live-URL ueber /live/resolve auf und liefert (url, headers)."""
	target = normalize_vavoo_live_url(link)
	res = mhub_geil_get("live", "/resolve", params={"url": target}, timeout=timeout, retries=retries)
	if isinstance(res, dict):
		return res.get("url") or "", res.get("headers") if isinstance(res.get("headers"), dict) else None
	if isinstance(res, list) and res and isinstance(res[0], dict):
		return res[0].get("url") or "", res[0].get("headers") if isinstance(res[0].get("headers"), dict) else None
	return "", None
    
SEARCH_CACHE_KEYS = ("seriesearch", "moviesearch", "personsearch", "globalsearch")

def search_cache_key(vid):
	"""Cache-Schluessel des Suchverlaufs zu einer Katalog-ID."""
	return {"person": "personsearch", "global": "globalsearch"}.get(vid) or ("seriesearch" if vid.startswith("serie") else "moviesearch")

def delete_search(params):
	if params["id"] == "all":
		for key in SEARCH_CACHE_KEYS:
			set_cache(key, {}, False)
		execute("Container.Refresh")
	else:
		key = search_cache_key(params["id"])
		cacheOk, history = get_cache(key)
		if not cacheOk or not isinstance(history, dict): history = {}
		if params.get("single"):
			history.pop(params.get("single"), None)
			set_cache(key, history, False)
			if not history: execute("Action(ParentDir)")
			else: execute("Container.Refresh")
		else:
			set_cache(key, {}, False)
			execute("Action(ParentDir)")

def selectDialog(list, heading=None, multiselect = False, preselect=False):
	if heading == 'default' or heading is None: heading = addonInfo('name')
	if multiselect: 
		if preselect==False: preselect=[]
		return dialog.multiselect(str(heading), list, preselect=preselect)
	return dialog.select(str(heading), list, preselect=preselect)

def set_cache(key, value, timeout=False):
	path = convertPluginParams(key)
	expires = None if timeout == False else int(time.time()) + int(timeout * 3600)
	text = json.dumps(value)
	_set_cache_property(path, expires, text)
	try:
		_db_write(path, expires, _encode_cache_text(text))
		_trim_cache(keep=path)
	except Exception:
		log(format_exc())

def get_cache(key, stale=False):
	"""(True, Wert) oder (False, None).

	Abgelaufene Eintraege gelten als Fehltreffer, bleiben aber gespeichert, bis das
	Groessenlimit greift. stale=True liefert sie trotzdem (Rueckfall bei Netzfehlern).
	"""
	path = convertPluginParams(key)
	now = int(time.time())
	keyfile = home.getProperty(path)
	if keyfile:
		try:
			r = json.loads(keyfile)
		except Exception:
			home.clearProperty(path)
			return False, None
		sigValidUntil = r.get('sigValidUntil', 0)
		if sigValidUntil == False or sigValidUntil > now:
			log(f"{key} from cache")
			return True, r.get('value')
		home.clearProperty(path)
	try:
		con = _db()
		row = con.execute("SELECT expires, value, last_access FROM cache WHERE key = ?", (path,)).fetchone()
	except Exception:
		log(format_exc())
		return False, None
	if row:
		expires, raw, last_access = row
		fresh = expires is None or expires > now
		if fresh or stale:
			try:
				text = _cache_text(raw)
				value = json.loads(text)
			except Exception:
				del_cache(path)
				return False, None
			if now - (last_access or 0) > _ACCESS_UPDATE_INTERVAL:
				try: con.execute("UPDATE cache SET last_access = ? WHERE key = ?", (now, path))
				except Exception: pass
			if fresh: _set_cache_property(path, expires, text)
			log(f"{key} from cache")
			return True, value
	return False, None

def get_cache_or_setting(setting):
	# Die Einstellung hat Vorrang: aendert der Nutzer Portal oder MAC von Hand,
	# gilt sofort der neue Wert. Der Cache dient nur noch als Rueckfall.
	a = addon.getSetting(setting)
	if a:
		cacheOk, cached = get_cache(setting)
		if not cacheOk or cached != a: set_cache(setting, a)
		return a
	cacheOk, a = get_cache(setting)
	return a if cacheOk else ""
	
def del_cache(key):
	path = convertPluginParams(key)
	try:
		home.clearProperty(path)
		_db().execute("DELETE FROM cache WHERE key = ?", (path,))
		log(f"Delete {key}")
	except Exception:
		pass

_SMALL_CAP_RE = re.compile(r"^LATIN LETTER SMALL CAPITAL ([A-Z]{1,2})$")
_STYLIZED_CHAR_CACHE = {"\u00df": "ss", "\u1e9e": "SS"}

def _fold_stylized_char(ch):
	cached = _STYLIZED_CHAR_CACHE.get(ch)
	if cached is not None:
		return cached
	cp = ord(ch)
	if 0x1F150 <= cp <= 0x1F169:
		res = chr(ord("A") + cp - 0x1F150)
	elif 0x1F170 <= cp <= 0x1F189:
		res = chr(ord("A") + cp - 0x1F170)
	elif cp == 0x1F1A5:
		res = "d"
	elif 0xE0041 <= cp <= 0xE005A:
		res = chr(ord("A") + cp - 0xE0041)
	elif 0xE0061 <= cp <= 0xE007A:
		res = chr(ord("a") + cp - 0xE0061)
	else:
		m = _SMALL_CAP_RE.match(unicodedata.name(ch, ""))
		res = m.group(1) if m else ch
	_STYLIZED_CHAR_CACHE[ch] = res
	return res

def ascii_group_title(title):
	raw = str(title or "")
	folded = "".join(ch if ord(ch) < 128 else _fold_stylized_char(ch) for ch in raw)
	clean = unicodedata.normalize("NFKD", folded).encode("ascii", "ignore").decode("ascii").strip()
	return clean if clean else raw.strip()

_GERMAN_GROUP_TOKENS = frozenset({
	"at", "austria", "austrian", "osterreich",
	"de", "deutsch", "deutschland", "german", "germany",
	"ch", "schweiz", "swiss", "switzerland", "dach",
})

def is_german_language_group(title):
	raw_title = str(title or "")
	if any(flag in raw_title for flag in ("🇦🇹", "🇩🇪", "🇨🇭")):
		return True
	normalized_title = ascii_group_title(raw_title).casefold()
	tokens = set(re.findall(r"[a-z0-9]+", normalized_title))
	return bool(tokens & _GERMAN_GROUP_TOKENS)

def filterout(name):
	if addon.getSetting("filter") == "true":
		name = name.encode().decode("ascii", errors="ignore")
		for r in(("   ", " "), ("  ", " "), ("SPORT1", "SPORT 1"), ("BIBELTV", "BIBEL TV"), ("DIGITALL", "DIGITAL"), ("EINS", "1"), ("ZWEI", "2"), ("DREI", "3"), ("SIEBEN", "7"), ("III", "3"), ("II", "2"), ("BR TV", "BR"), ("ʜᴅ", "")): name = name.replace(*r).strip()
		if "BLACK" in name: return "AXN BLACK"
		if "E!" in name: return "E! ENTERTAINMENT"
		elif "AXN" in name or "WHITE" in name: return "AXN WHITE"
		elif "SONY" in name: return "AXN BLACK"
		elif "WARNER" in name or "TNT" in name:
			if "SERIE" in name: return "WARNER TV SERIE"
			elif "FILM" in name: return "WARNER TV FILM"
			elif "COMEDY" in name: return "WARNER TV COMEDY"
		elif all(ele in name for ele in ["1", "2", "3"]): return "1-2-3 TV"
		elif "CENTRAL" in name or "VIVA" in name: return "COMEDY CENTRAL"
		elif "NICK" in name:
			if "EON" in name: return "NICKELODEON"
			elif "TOONS" in name: return "NICKTOONS"
			elif "J" in name: return "NICK JUNIOR"
		elif "ANIXE" in name: return "ANIXE+" if "+" in name else "ANIXE"
		elif "ERSTE" in name and "DAS" in name: return "ARD"
		elif "ZDF" in name:
			if "INFO" in name: return "ZDF INFO"
			elif "NEO" in name: return "ZDF NEO"
			else: return "ZDF"
		elif "FERNSEHEN" in name: 
			if "BR" in name or "BAY" in name: return "BR"
			elif "HR" in name: return "HR"
		elif "DISNEY" in name:
			if "CHANNEL" in name: return "DISNEY CHANNEL"
			elif "J" in name: return "DISNEY JUNIOR"
		elif "SPIEGEL" in name or "CURIOSITY" in name:
			return "SPIEGEL GESCHICHTE" if "GESCHICHTE" in name else "CURIOSITY CHANNEL"
		elif "INVESTIGATION" in name or "A&E" in name: return "CRIME + INVESTIGATION"
		elif "WELT" in name: return "WELT DER WUNDER" if "WUNDER" in name else "WELT"
		elif "GEO" in name:
			if "WILD" in name: return "NAT GEO WILD"
			return "NATIONAL GEOGRAPHIC" if "NAT" in name else "GEO TV"
		elif "N-TV" in name or "NTV" in name: return "NTV"
		elif "PLANET" in name: 
			 return "ANIMAL PLANET" if "ANIMAL" in name else "PLANET"
		elif "TELE" in name and "5" in name: return "TELE 5"
		elif "VOX" in name:
			if "UP" in name or "+" in name: return "VOX UP"
			else: return "VOX"
		if "ORF" in name:
			if "SPORT" in name: return "ORF SPORT"
			if "3" in name: return "ORF 3"
			if "2" in name: return "ORF 2"
			if "1" in name: return "ORF 1"
			if "I" in name: return "ORF 1"
		elif "RTL" in name:
			if "SPORT" in name or "LUXE" in name: name=name
			elif "CRIME" in name: return "RTL CRIME"
			elif "SUPER" in name: return "SUPER RTL"
			elif "PLUS" in name or "UP" in name: return "RTL UP"
			elif "PASSION" in name: return "RTL PASSION"
			elif "LIVING" in name: return "RTL LIVING"
			elif "2" in name: return "RTL 2"
			elif "TOTALLY" in name: return "TOTALLY TURTLES"
			else: return "RTL"
		elif "KABE" in name:
			if "CLA" in name: return "KABEL 1 CLASSICS"
			return "KABEL 1 DOKU" if "DO" in name else "KABEL 1"
		elif "PRO" in name:
			if "FUN" in name: return "PRO 7 FUN"
			return "PRO 7 MAXX" if "MAXX" in name else "PRO 7"
		elif "EUROSPORT" in name:
			if "1" in name: return "EUROSPORT 1"
			if "2" in name: return "EUROSPORT 2"
		elif "ATV" in name:
			return "ATV 2" if "2" in name else "ATV"
		elif "SAT" in name:
			if "3" in name: return "3 SAT"
			elif "1" in name:
				if "GOLD" in name: return "SAT 1 GOLD"
				if "EMOT" in name: return "SAT 1 EMOTIONS"
				else: return "SAT 1"
		elif "SKY" in name:
			if not any(ele in name for ele in ["BUNDES", "SPORT", "SELECT", "BOX"]):
				if "DO" in name: return "SKY DOCUMENTARIES"
				elif "REPLAY" in name: return "SKY REPLAY"
				elif "CASE" in name: return "SKY SHOWCASE"
				elif "ATLANTIC" in name: return "SKY ATLANTIC"
				elif "ACTION" in name: return "SKY CINEMA ACTION"
				elif "HIGHLIGHT" in name or "BEST" in name: return "SKY CINEMA HIGHLIGHTS"
				elif "COMEDY" in name: return "SKY COMEDY"
				elif "FAMI" in name: return "SKY CINEMA FAMILY"
				elif "CLASS" in name or "NOSTALGIE" in name: return "SKY CINEMA CLASSICS"
				elif "KRIM" in name: return "SKY KRIMI"
				elif "CRIME" in name: return "SKY CRIME"
				elif "NATURE" in name: return "SKY NATURE"
				elif "SHOWS" in name: return "SKY SERIEN & SHOWS"
				elif "SPECIAL" in name: return "SKY CINEMA SPECIAL"
				elif "PREMIE" in name: return "SKY CINEMA PREMIEREN +24" if "24" in name else "SKY CINEMA PREMIEREN"
				elif ("ONE" in name or "1" in name) and not "CINEMA" in name: return "SKY ONE"
		elif "PULS" in name:
			if "24" in name: return "PULS 24"
			elif "4" in name: return "PULS 4"
		elif "DO" in name and "24" in name: return "N24 DOKU"
		for keyword in  [("ALLGAU" ,"ALLGAU TV"), ("HEIMA" ,"HEIMATKANAL"), ("ALPHA", "ARD ALPHA"), ("UNIVERSAL" ,"UNIVERSAL TV"), ("SERVUS" ,"SERVUS TV"), ("FOXI", "FIX & FOXI"), ("FOX" ,"SKY REPLAY"), ("STREET" ,"13TH STREET"), ("ZEE" ,"ZEE ONE"), ("DELUX" ,"DELUXE MUSIC"), ("DISCO" ,"DISCOVERY"), ("TAGESSCHAU" ,"TAGESSCHAU 24"), ("VISION" ,"MOTORVISION"), ("AUTO" ,"AUTO MOTOR SPORT"), ("ROMANCE" ,"ROMANCE TV"), "SIXX", "SWR", "EURONEWS", "ARTE", "MTV", "ARD", "MDR", "NDR", "RBB", "PHOENIX", "KIKA", "WDR", "TLC", "DMAX", "HISTORY", "SYFY", "NITRO", "JUKEBOX", "KINOWELT", "WAIDWERK"]:
			if isinstance(keyword, tuple):
				if keyword[0] in name: return keyword[1]
			elif keyword in name: return keyword
		if name == "SR FERNSEHEN" or name == "SR" or "SRF" in name: return "SRF"
	return re.sub(r"(^(DE|AT|CH) ?(:|\||-)| (\|\w|(F|Q|U)?HD\+?|(2|4|8)K|(720|1080|2160)p?|AUSTRIA|GERMANY|DEUTSCHLAND|HEVC|H265|RAW|SD|YOU)|(\(|\[).*?(\)|\])| (DE|\.\D)$)", "", name).strip()

TMDB_API_KEY = "86dd18b04874d9c94afadde7993d94e3"

def _tmdb_translation(translations, field):
	"""Deutscher Text aus TMDb-'translations', sonst Englisch, sonst None."""
	english = None
	for entry in translations or []:
		text = (entry.get("data") or {}).get(field)
		if not text: continue
		if entry.get("name") == "Deutsch" or entry.get("iso_639_1") == "de": return text
		if english is None and entry.get("name") == "English": english = text
	return english

def getGenresFromIDs(genresID):
	tmdb_genres = {12: "Abenteuer", 14: "Fantasy", 16: "Animation", 18: "Drama", 27: "Horror", 28: "Action", 35: "Komödie", 36: "Historie", 37: "Western", 53: "Thriller", 80: "Krimi", 99: "Dokumentarfilm", 878: "Science Fiction", 9648: "Mystery", 10402: "Musik", 10749: "Liebesfilm", 10751: "Familie", 10752: "Kriegsfilm", 10759: "Action & Adventure", 10762: "Kids", 10763: "News", 10764: "Reality", 10765: "Sci-Fi & Fantasy", 10766: "Soap", 10767: "Talk", 10768: "War & Politics", 10770: "TV-Film"}
	sGenres = []
	for gid in genresID:
		genre = tmdb_genres.get(gid)
		if genre: sGenres.append(genre)
	return sGenres

def get_meta(param):
	media_type, tmdb_id = param["id"].replace("series", "tv").split(".")
	_meta, _art, _property, _cast, _episodes= {}, {}, {}, [], []
	_meta["writer"],_meta["director"] = [],[]
	trailer_url = "plugin://plugin.video.youtube/play/?video_id=%s"
	lang = "de-DE" #Addon().getSetting("tmdb_lang")
	api_key = TMDB_API_KEY
	append_to_response = "credits,videos,external_ids,content_ratings,keywords,translations"
	if media_type == "movie": append_to_response = append_to_response.replace("content_ratings", "release_dates")
	poster = "https://image.tmdb.org/t/p/%s" % "w342" #Addon().getSetting("poster_tmdb")
	fanart = "https://image.tmdb.org/t/p/%s" % "w1280" #Addon().getSetting("backdrop_tmdb")
	tmdb_url = "https://api.themoviedb.org/3/%s/%s" % (media_type, tmdb_id)
	url_params = {"language":lang, "api_key":api_key, "append_to_response":append_to_response}
	_meta["mediatype"] = media_type.replace("tv", "tvshow")
	
	def setInfo(key, value):
		if value: _meta[key] = value

	def setproperties(key, value):
		if value: _property[key] = value

	def fetch(cache_key, url):
		"""TMDb-Abfrage mit Cache; {} bei Fehler. Jede URL wird aus der Basis-URL gebaut."""
		cacheOk, data = get_cache(cache_key)
		if cacheOk and isinstance(data, dict): return data
		try: data = request_json("GET", url, params=url_params, timeout=10, retries=1)
		except Exception:
			log(L(30720) % (url, format_exc()))
			cacheOk, data = get_cache(cache_key, stale=True)
			return data if cacheOk and isinstance(data, dict) else {}
		if not isinstance(data, dict) or data.get("success") is False: return {}
		set_cache(cache_key, data, META_CACHE_HOURS)
		return data

	def season_meta():
		return fetch({"id": param["id"], "s": param["s"]}, "%s/season/%s" % (tmdb_url, param["s"]))

	meta = fetch({"id": param["id"]}, tmdb_url)
	if not meta: return
	_seasons = [i for i in meta["seasons"] if i["season_number"] != 0] if meta.get("seasons") else []
	_ids = {"tmdb": tmdb_id}
	external_ids = meta.get("external_ids")
	if external_ids and  external_ids.get("imdb_id"):
		_ids["imdb"] = external_ids["imdb_id"]
		setInfo("imdbnumber", external_ids["imdb_id"])
	if external_ids and  external_ids.get("tvdb_id"): _ids["tvdb"] = external_ids["tvdb_id"]
	setproperties("homepage", meta.get("homepage"))
	setInfo("title", meta.get("title", meta.get("name")))
	setInfo("tvshowtitle", meta.get("name"))
	setInfo("rating", meta.get("vote_average"))
	setInfo("votes", meta.get("vote_count"))
	belongs_to_collection = meta.get("belongs_to_collection")
	if belongs_to_collection:
		setInfo("setid", belongs_to_collection.get("id"))
		setInfo("set", belongs_to_collection.get("name"))
	setInfo("duration", (meta.get("runtime") or 0)*60)
	setInfo("originaltitle", meta.get("originalName", meta.get("original_title", meta.get("original_name"))))
	if meta.get("genres"): setInfo("genre", [i["name"] for i in meta["genres"]])
	elif meta.get("genre_ids"): setInfo("genre", getGenresFromIDs(meta["genre_ids"]))
	setInfo("plot", _tmdb_translation((meta.get("translations") or {}).get("translations"), "overview"))
	setInfo("premiered", meta.get("release_date", meta.get("first_air_date", meta.get("releaseDate"))))
	if len(_meta.get("premiered", "0")) == 10: _meta["year"] = int(_meta["premiered"][:4])
	setInfo("status", meta.get("status"))
	setInfo("tagline", meta.get("tagline"))
	keywords = meta.get("keywords", {})
	tags = keywords.get("results", keywords.get("keywords",{}))
	if tags: setInfo("tag", [i["name"] for i in tags])
	results = meta.get("release_dates", meta.get("content_ratings", {})).get("results")
	results = [i for i in results if i["iso_3166_1"] == "DE"] if results else []
	if results:
		for release in results:
			if release["iso_3166_1"] == "DE":
				if release.get("rating"): setInfo("mpaa", release.get("rating"))
				else:
					for release_date in release["release_dates"]:
						if release_date["type"] == 3: setInfo("mpaa", release_date.get("certification"))
	if meta.get("backdrop_path"): _art["banner"] = fanart + meta["backdrop_path"]
	if meta.get("poster_path"): _art["poster"] = poster + meta["poster_path"]
	if meta.get('budget') and meta['budget'] !=0: setproperties("Budget", '${:,}'.format(meta['budget']))
	if meta.get('revenue') and meta['revenue'] !=0: setproperties("Revenue", '${:,}'.format(meta['revenue']))
	setproperties("TotalSeasons", meta.get("number_of_seasons"))
	setproperties("TotalEpisodes", meta.get("number_of_episodes"))
	if meta.get("production_countries"): _meta["country"] = [i["name"] for i in meta["production_countries"]]
	if meta.get("production_companies"): _meta["studio"] = [i["name"] for i in meta["production_companies"]]
	if meta.get("trailers") and "youtube" in meta["trailers"]:
		for t in meta["trailers"]["youtube"]:
			if t["type"] == "Trailer": setInfo("trailer", trailer_url % t["source"])
	elif meta.get("videos",{}).get("results"):
		for t in meta["videos"]["results"]:
			if t["type"] == "Trailer" and t["site"] == "YouTube": setInfo("trailer", trailer_url % t["key"])
	if param.get("s"):
		_meta["mediatype"] = "season"
		_meta["season"] = param["s"]
		season = next((i for i in _seasons if i["season_number"] == int(param["s"])), None)
		if season is None: return
		_meta["title"] = season["name"]
		if season.get("overview"): 
			setInfo("plot", season.get("overview"))
		else:
			seasonmeta = season_meta()
			setInfo("plot", _tmdb_translation((seasonmeta.get("translations") or {}).get("translations"), "overview"))
		_meta["sortepisode"] = season["episode_count"]
		setproperties("TotalEpisodes", season["episode_count"])
		setInfo("aired", season.get("air_date"))
		if _meta.get("aired")  and len(_meta["aired"]) == 10: _meta["year"] = int(_meta["aired"][:4])
		if season.get("poster_path"): _art["poster"] = poster + season["poster_path"]
	if param.get("s") and param.get("e"):
		_meta["mediatype"] = "episode"
		_meta["episode"] = int(param.get("e"))
		meta = season_meta()
		_episodes = meta.get("episodes") or []
		episode = next((i for i in _episodes if i["episode_number"] == int(param["e"])), None)
		if episode is None: return
		_meta["title"] = episode["name"] if episode.get("name") else L(30155) % (param["s"], param["e"])
		if episode.get("overview") and episode.get("name"):
			_meta["plot"] = episode.get("overview")
		else:
			key = {"id": param["id"], "s": param["s"], "e": param["e"]}
			episodemeta = fetch(key, "%s/season/%s/episode/%s" % (tmdb_url, param["s"], param["e"]))
			translations = (episodemeta.get("translations") or {}).get("translations")
			setInfo("plot", _tmdb_translation(translations, "overview"))
			setInfo("title", _tmdb_translation(translations, "name"))
		_meta["aired"] = episode.get("air_date")
		setInfo("rating", episode.get("vote_average"))
		setInfo("votes", episode.get("vote_count"))
		if _meta.get("aired")  and len(_meta["aired"]) == 10: _meta["year"] = int(_meta["aired"][:4])
		setInfo("code", episode.get("production_code"))
		if episode.get("runtime"): _meta["duration"] = episode["runtime"]*60
		if episode.get("still_path"): _art["thumb"] = poster + episode["still_path"]
		if episode.get("crew"):
			for crew in episode["crew"]:
				if crew["department"] == "Directing": _meta["director"].append(crew["name"])
				elif crew["department"] == "Writing": _meta["writer"].append(crew["name"])
		if episode.get("guest_stars"):
			for i in episode["guest_stars"]:
				if i.get("profile_path"): _cast.append({"name":i["name"], "role":i["character"], "thumbnail": poster + i["profile_path"], "order": i["order"]})
				else:
					if i.get("name"): _cast.append({"name":i.get("name", ""), "role":i.get("character", ""), "order": i.get("order", 0)})
	if _meta["mediatype"] in ["movie", "episode"]: _property["IsPlayable"] = "true"
	casts = meta.get("credits",{}).get("cast")
	crews = meta.get("credits",{}).get("crew")
	if crews:
		for crew in crews:
			if crew["job"] == "Director": _meta["director"].append(crew["name"])
			if crew["department"] == "Writing": _meta["writer"].append(crew["name"])
	created_by =  meta.get("created_by")
	if created_by:
		for i in created_by:
			_meta["director"].append(i["name"])
	if casts:
		for a in casts:
			cast = {"name":a["name"], "role":a["character"], "order": a["order"]}
			if a.get("profile_path"): cast["thumbnail"] = poster + a["profile_path"]
			_cast.append(cast)
	return {"infos":_meta, "art":_art, "properties":_property, "cast":_cast, "ids":_ids, "seasons":_seasons, "episodes":_episodes}

def log(msg, header=""):
	if addon.getSetting("debug") == "true":
		try: msg = json.dumps(msg, indent=4)
		except Exception:
			pass
		if header: header += "\n"
		xbmc.log("\n####VAVOOTO####\n%s%s\n########" % (header, msg), xbmc.LOGINFO)
		return
	# Debug aus: grosse Strukturen NICHT serialisieren (json.dumps auf Kanal-/
	# Kataloglisten kostet auch dann, wenn die Zeile nur als LOGDEBUG rausgeht).
	if isinstance(msg, str):
		text = msg if len(msg) <= 1000 else msg[:1000] + "…"
	else:
		text = "<%s>" % type(msg).__name__
	xbmc.log("####VAVOOTO#### %s%s" % ("%s " % header if header else "", text), xbmc.LOGDEBUG)

def showFailedNotification(msg=L(30149)):
	log(msg)
	dialog.notification("VAVOO.TO", msg, addonInfo("icon"), 5000)
	sys.exit()
	
def addDir(name, params, iconimage="DefaultFolder.png", isFolder=True, context=None):
	if context is None:
		context = []
	liz = ListItem(name)
	liz.setArt({"icon":iconimage, "thumb":iconimage})
	plot = " "
	if not context: context.append((L(30150), "RunPlugin(%s?action=settings)" % sys.argv[0]))
	if name == L(30154):
		plot = L(30152)
		context.append((L(30151), "RunPlugin(%s?action=delallTvFavorit)" % sys.argv[0]))
	liz.addContextMenuItems(context)
	infoLabels={"title": name, "plot": plot}
	info_tag = ListItemInfoTag(liz, 'video')
	info_tag.set_info(infoLabels)
	add(params, liz, isFolder)

def addDir2(name_, icon_, action, context=None, isFolder=True, **params):
	if context is None:
		context = []
	params["action"] = action
	iconimage = getIcon(icon_)
	addDir(name_, params, iconimage, isFolder, context)

def createListItem(params):
	data = get_meta(params)
	if not data: return
	infos = data["infos"]
	if params.get("e"):o = ListItem("S%sxE%s %s" %(params["s"], params["e"], infos["title"]) , infos["title"])
	else: o = ListItem('%s (%s)' %(infos["title"], infos["year"])) if 'year' in infos and infos["year"] else ListItem(infos["title"])
	o.setProperties(data["properties"])
	art = data["art"]
	if art.get("poster"): art["icon"] = art["poster"]
	if art.get("thumb"): art["poster"] = art["thumb"]
	o.setArt(art)
	info_tag = ListItemInfoTag(o, 'video')
	info_tag.set_info(infos)
	info_tag.set_cast(data["cast"])
	info_tag.set_unique_ids(data["ids"], "tmdb")
	return o

def yesno(heading, line1, line2='', line3='', nolabel='', yeslabel=''):
	return dialog.yesno(heading, line1+"\n"+line2+"\n"+line3, nolabel, yeslabel)
	
def ok(heading, line1, line2='', line3=''):
	return dialog.ok(heading, line1+"\n"+line2+"\n"+line3)

def getIcon(name):
	if exists("%s/resources/art/%s.png" % (addonpath ,name)):return "%s/resources/art/%s.png" % (addonpath ,name)
	elif exists("special://skin/extras/videogenre/%s.png" % name): return translatePath("special://skin/extras/videogenre/%s.png" % name)
	else: return  "%s.png" % name

def end(succeeded=True, cacheToDisc=True):
	return xbmcplugin.endOfDirectory(int(sys.argv[1]), succeeded=succeeded, cacheToDisc=cacheToDisc)
	
def add(params, o, isFolder=False):
	return xbmcplugin.addDirectoryItem(int(sys.argv[1]), url_for(params), o, isFolder)

def set_category(cat):
	xbmcplugin.setPluginCategory(int(sys.argv[1]), cat)

def set_content(cont):
	xbmcplugin.setContent(int(sys.argv[1]), cont)
	
def set_resolved(item):
	xbmcplugin.setResolvedUrl(int(sys.argv[1]), True, item)

def resolve_failed():
	"""Kodi mitteilen, dass nichts abgespielt wird (Abbruch oder kein Stream), statt es warten zu lassen."""
	try:
		handle = int(sys.argv[1])
	except (IndexError, ValueError):
		return
	if handle > 0:
		xbmcplugin.setResolvedUrl(handle, False, ListItem())

def sort_method():
	xbmcplugin.addSortMethod(int(sys.argv[1]), xbmcplugin.SORT_METHOD_VIDEO_TITLE)

def convertPluginParams(params):
	if isinstance(params, dict):
		p = []
		for key, value in list(params.items()):
			if isinstance(value, int):
				value = str(value)
			p.append(urlencode({key: value}))
		params = '&'.join(p)
	return params

def url_for(params):
	return "%s?%s" % (sys.argv[0], convertPluginParams(params))
