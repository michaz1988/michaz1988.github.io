# -*- coding: utf-8 -*-
import re
import unicodedata

from vavoo.utils import *

# Echte Player (StbEmu, IPTV Stalker, MySTB) raten keine Pfadlisten, sondern
# lesen die Lade-Adresse aus der portaleigenen Seite. Die ajax_loader-Zeile aus
# xpcom.common.js / common.js liefert den Datei-Teil, meist /portal.php.
_AJAX_LOADER_RE = re.compile(r'''ajax_?loader\s*[=:]\s*[^;\n]*?["']([^"';\n]*?(?:load|portal)\.php)["']''', re.I)

def _portal_base(url):
	"""scheme://host:port der Portal-URL."""
	parsed = urlparse(url if "://" in str(url) else "http://" + str(url))
	return "%s://%s" % (parsed.scheme, parsed.netloc)

def _portal_flag(value):
	return str(value).strip().lower() in ("1", "true", "yes")

def _stalker_net_error(exc):
	"""True bei Transport-/DNS-/Timeout-Fehlern - dann liegt es NICHT an der MAC."""
	s = ("%r %s" % (exc, exc)).lower()
	return any(k in s for k in (
		"timeout", "timed out", "connectionerror", "connection aborted", "connection reset",
		"connection refused", "nameresolution", "failed to resolve", "no address associated",
		"maxretryerror", "unreachable", "temporary failure", "[errno 7]", "[errno 111]",
		"[errno 104]", "[errno 110]", "[errno 101]", "remotedisconnected", "read timed out",
	))

def _is_german_language_group(title):
	raw_title = str(title)
	if any(flag in raw_title for flag in ("🇦🇹", "🇩🇪", "🇨🇭")):
		return True
	normalized_title = unicodedata.normalize("NFKD", raw_title)
	normalized_title = normalized_title.encode("ascii", "ignore").decode("ascii").casefold()
	tokens = set(re.findall(r"[a-z0-9]+", normalized_title))
	return bool(tokens.intersection({
		"at", "austria", "austrian", "osterreich",
		"de", "deutsch", "deutschland", "german", "germany",
		"ch", "schweiz", "swiss", "switzerland", "dach",
	}))

# Fenster-Property fuer das Stalker-Token; mit Addon-Kennung, damit andere Addons sie nicht ueberschreiben
_TOKEN_PROPERTY = "%s.stalker_token" % addonID

class Token:
	def __init__(self, value=None, time=0, mac=None, url=None):
		self.value = value
		self.time = time
		self.mac = mac
		self.url = url

def _set_blocked():
	setSetting("account_info", "IP BLOCKED")
	setSetting("portal_ok", "IP BLOCKED")
	setSetting("stalker", "false")


def _stalk_cache():
	"""Cache-Dauer (Stunden) fuer Sender-/Gruppenlisten des Portals."""
	try: return int(getSetting("stalk_cache"))
	except (TypeError, ValueError): return 5


def _preselected_group_ids(genres_map):
	"""Vorausgewaehlte Gruppen-IDs, die das Portal wirklich hat: die gespeicherte
	Auswahl (stalker_groups), sonst bzw. wenn davon keine am Portal ist - wie die
	Vorauswahl im Gruppen-Dialog - die deutschsprachigen Gruppen."""
	genres_map = genres_map or {}
	portal_ids = set(str(gid) for gid in genres_map.values())
	cacheOk, chosen = get_cache("stalker_groups")
	if cacheOk and chosen:
		ids = set(str(g) for g in chosen) & portal_ids
		if ids: return ids
	return set(str(gid) for title, gid in genres_map.items() if _is_german_language_group(title))


def _chan_entry(a, genre_id=None):
	"""Normalisierter Sender-Eintrag (Form von sta_channels)."""
	return {
		"name": a["name"],
		"cmd": a["cmd"],
		"use_http_tmp_link": a.get("use_http_tmp_link", 0),
		"use_load_balancing": a.get("use_load_balancing", 0),
		"tv_genre_id": a.get("tv_genre_id") if genre_id is None else genre_id,
	}


class StalkerPortal:
	def __init__(self, portal_url, mac, persist=True, endpoint=None):
		self.url = portal_url
		self.persist = persist          # False = Probe-Instanz (kein Token/faultymac/Block-Status global speichern)
		if not endpoint and persist:
			cacheOk, ep = get_cache({"id": "stalker_endpoint", "url": portal_url})
			if cacheOk and ep: endpoint = ep
		self.portal_url = endpoint if endpoint else portal_url.rstrip("/").replace('/c', '/server/load.php')
		self.mac = mac.strip()
		self.__token = Token()
		self.__load_cache()
		self.headers = self.generate_headers()
		self.backoff_factor = 1
		self._net_error = False
		self.last_reason = ""
		self.complete_groups = None

	def __load_cache(self):
		try:
			self.__token.__dict__ = json.loads(home.getProperty(_TOKEN_PROPERTY))
			log('Loading token from cache')
		except Exception:
			log('No token in cache')

	def __save_cache(self):
		# In-Memory-Zustand immer aktuell halten (verhindert unnötigen Doppel-Handshake)
		self.__token.time = time.time()
		self.__token.mac = self.mac
		self.__token.url = self.portal_url
		if not self.persist:
			return
		log('Saving token to cache')
		home.setProperty(_TOKEN_PROPERTY, json.dumps(self.__token.__dict__))

	def generate_headers(self, include_auth=True, custom_headers=None):
		# Header wie der Player 'IPTV Stalker' beim angemeldeten STB-Request:
		# MAG254-Kennung, Accept-Charset, kein Pragma, Token NUR in Authorization
		# (nicht im Cookie).
		headers = {}
		headers["Accept"] = "*/*"
		headers["User-Agent"] = 'Mozilla/5.0 (QtEmbedded; U; Linux; C) AppleWebKit/533.3 (KHTML, like Gecko) MAG200 stbapp ver: 4 rev: 2721 Mobile Safari/533.3'
		headers["Referer"] = self.url
		headers["Accept-Language"] = "en-US,*"
		headers["Accept-Charset"] = "UTF-8,*;q=0.8"
		headers["X-User-Agent"] = "Model: MAG254; Link: WiFi"
		if include_auth and self.__token.value:
			headers["Authorization"] = "Bearer %s" % self.__token.value
		headers["Host"] = urlparse(self.portal_url).netloc
		headers["Cookie"] = self.generate_cookies()
		headers["Connection"] = "Close"
		headers["Accept-Encoding"] = "gzip, deflate"
		if custom_headers:
			headers.update(custom_headers)
		log("Generated headers: %s" % headers)
		return headers

	def stream_headers(self):
		"""Header fuer Stream-Anfragen: ohne den Host des Portals, der Stream liegt oft auf einem anderen Server."""
		return {k: v for k, v in self.headers.items() if k.lower() != "host"}

	def generate_cookies(self):
		# wie 'IPTV Stalker': MAC in Grossbuchstaben, nur mac/stb_lang/timezone,
		# KEIN Token im Cookie.
		cookies = {"mac": quote(self.mac.upper()), "stb_lang": "en", "timezone": quote("Europe/Paris")}
		return "; ".join(["%s=%s" % (key, value) for key, value in cookies.items()])

	def _retry_wait(self, attempt):
		sleep_time = self.backoff_factor * (2 ** (attempt - 1))
		log("Retrying after %s seconds..." % sleep_time)
		monitor.waitForAbort(sleep_time)

	def make_request_with_retries(self, params, retries=0, timeout=5, block_on_403=True):
		if params.get("action") not in ("handshake", "get_profile"):
			if self.ensure_token() == "IP BLOCKED":
				return "IP BLOCKED"
		params["JsHttpRequest"] = "1-xml"
		self._net_error = False
		for attempt in range(1, retries + 2):
			try:
				neterr = False
				try:
					log("Attempt %s: GET %s with params=%s" % (attempt, self.portal_url, params))
					response = request("GET", self.portal_url, params=params, headers=self.headers, timeout=timeout, retries=0)
					log("Received response: %s" % response.status_code)
					a = response.text
					blocked = response.status_code == 403 or "IP adresiniz engellenmistir." in a
					failed = response.status_code >= 400 or blocked or "js" not in a
				except Exception as e:
					log("Erster Portalversuch fehlgeschlagen: %s" % repr(e)[:150])
					a = ""
					blocked = False
					failed = True
					neterr = _stalker_net_error(e)
				if failed and self.headers.get("User-Agent") != BROWSER_UA:
					log("Zweiter Versuch mit Chrome User-Agent")
					chrome_headers = dict(self.headers)
					chrome_headers["User-Agent"] = BROWSER_UA
					try:
						response = request("GET", self.portal_url, params=params, headers=chrome_headers, timeout=timeout, retries=0)
						a = response.text
						blocked = response.status_code == 403 or "IP adresiniz engellenmistir." in a
						failed = response.status_code >= 400 or blocked or "js" not in a
						if not failed:
							self.headers = chrome_headers
							neterr = False
					except Exception as e:
						log("Chrome-Versuch fehlgeschlagen: %s" % repr(e)[:150])
						a = ""
						failed = True
						neterr = neterr or _stalker_net_error(e)
				if blocked:
					log("Abbruch: Portal blockiert")
					if block_on_403 and self.persist:
						_set_blocked()
					return "IP BLOCKED"
				if "js" in a:
					return json.loads(a)["js"]
				if neterr:
					# Netz-/Portalproblem -> MAC NICHT als defekt markieren, aber vor
					# dem naechsten Versuch mit Backoff warten (kein Sofort-Hammern).
					self._net_error = True
					if attempt <= retries:
						self._retry_wait(attempt)
						continue
					log("All %s attempts failed for URL %s" % (attempt, self.portal_url))
					return None
				# Portal hat geantwortet, aber ohne gueltige js-Daten -> MAC defekt.
				# Ein Retry aendert daran nichts -> sofort abbrechen.
				if self.persist:
					cacheOk, faultymac = get_cache("faultymac")
					if not cacheOk: faultymac = {}
					faultymac.setdefault(self.url, [])
					if self.mac not in faultymac[self.url]:
						faultymac[self.url].append(self.mac)
					set_cache("faultymac", faultymac, 12)
				return None
			except Exception:
				log(format_exc())
			if attempt <= retries:
				self._retry_wait(attempt)
			else:
				log("All %s attempts failed for URL %s" % (attempt, self.portal_url))
		return None

	def handshake(self):
		token = None
		try:
			_params = {"type": "stb", "action": "handshake"}
			response = self.make_request_with_retries(_params)
			if response == "IP BLOCKED": return "IP BLOCKED"
			token = response.get("token")
		except Exception:
			log(format_exc())
		if token:
			self.__token.value = token
			self.__save_cache()
			self.headers["Authorization"] = "Bearer %s" % token

	def ensure_token(self):
		if self.__token.mac != self.mac or self.__token.url != self.portal_url or self.__token.value is None:
			log("Token not present. Performing handshake to obtain token.")
			a = self.handshake()
			if a == "IP BLOCKED": return a
			return self.get_profile()
		elif (time.time() - self.__token.time) > 120:
			log("Token expired. Performing refresh to obtain new token.")
			return self.get_profile()
		else: log("Existing token is still valid.")

	def get_profile(self):
		params = {
			"type": "stb",
			"action": "get_profile",
			"hd": "1",
			"ver": "ImageDescription: 0.2.18-r23-250; ImageDate: Thu Sep 13 11:31:16 EEST 2018; PORTAL version: 5.6.2; API Version: JS API version: 343; STB API version: 146; Player Engine version: 0x58c",
			"num_banks": "2",
			"stb_type": "MAG250",
			"client_type": "STB",
			"image_version": "218",
			"video_out": "hdmi",
			"auth_second_step": "1",
			"hw_version": "1.7-BD-00",
			"not_valid_token": "0",
			"hw_version_2": sha1(self.mac.encode()).hexdigest(),
			"timestamp": int(time.time()),
			"api_signature": "262",
			"prehash": ""
		}
		try:
			response = self.make_request_with_retries(params)
			if response == "IP BLOCKED":
				return "IP BLOCKED"
			token = response.get("token")
			if token:
				log("Profile token updated: %s" % token)
				self.__token.value = token
		except Exception:
			log(format_exc())
		else:
			self.__save_cache()
			self.headers["Authorization"] = "Bearer %s" % self.__token.value
			log("function get_profile Updatet headers: %s" % self.headers)
			if self.persist:
				self.watchdog()

	def probe(self):
		"""Schnelltest einer MAC: Handshake + Profil + Account-Info, keine Senderliste.
		Rueckgabe: OK | EXPIRED | INVALID | BLOCKED | NETWORK"""
		self._net_error = False
		try:
			r = self.make_request_with_retries({"type": "stb", "action": "handshake"})
		except Exception as exc:
			return "NETWORK" if _stalker_net_error(exc) else "INVALID"
		if r == "IP BLOCKED":
			return "BLOCKED"
		if not isinstance(r, dict) or not r.get("token"):
			return "NETWORK" if self._net_error else "INVALID"
		self.__token.value = r["token"]
		self.__token.mac = self.mac
		self.__token.url = self.portal_url
		self.__token.time = time.time()
		self.headers["Authorization"] = "Bearer %s" % r["token"]
		try:
			self.get_profile()
			info = self.get_account_info()
		except Exception as exc:
			return "NETWORK" if _stalker_net_error(exc) else "OK"
		if info == "IP BLOCKED":
			return "BLOCKED"
		if not isinstance(info, dict):
			return "NETWORK" if self._net_error else "OK"
		phone = info.get("phone")
		if phone:
			try:
				if time.time() + 43200 > datetime.timestamp(parse(phone)):
					return "EXPIRED"
			except Exception:
				pass
		return "OK"

	def probe_handshake(self, timeout=6):
		"""Nur Handshake: prueft, ob dieser Portal-Pfad ueberhaupt antwortet.
		Rueckgabe: OK | BLOCKED | NETWORK | INVALID"""
		self._net_error = False
		try:
			r = self.make_request_with_retries({"type": "stb", "action": "handshake"}, retries=0, timeout=timeout)
		except Exception as exc:
			return "NETWORK" if _stalker_net_error(exc) else "INVALID"
		if r == "IP BLOCKED":
			return "BLOCKED"
		if isinstance(r, dict) and r.get("token"):
			return "OK"
		return "NETWORK" if self._net_error else "INVALID"

	def watchdog(self):
		return self.make_request_with_retries({
			"type": "watchdog",
			"action": "get_events",
			"init": "0",
			"cur_play_type": "1",
			"event_active_id": "0"
		}, block_on_403=False)

	def get_account_info(self):
		_params = {"type": "account_info", "action": "get_main_info"}
		return self.make_request_with_retries(_params)

	def genres(self, cached=False):
		"""Gruppen {Titel: ID} | 'IP BLOCKED'. cached=True nutzt die zuletzt geholte
		Liste (sta_genres) - check() holt sie dagegen immer frisch."""
		if cached:
			cacheOk, g = get_cache("sta_genres")
			if cacheOk and isinstance(g, dict) and g: return g
		groups = self.make_request_with_retries({"type": "itv", "action": "get_genres"}, retries=2, timeout=10)
		if groups == "IP BLOCKED":
			return "IP BLOCKED"
		if not groups: return {}
		categories = {}
		for i in groups:
			if i.get("title") and i.get("id") and i.get("id") != "*":
				categories[i.get("title")] = i.get("id")
		categories = dict(sorted(categories.items()))
		if categories: set_cache("sta_genres", categories, _stalk_cache())
		return categories

	def _blacklist(self):
		cacheOk, fm = get_cache("faultymac")
		if not cacheOk or not isinstance(fm, dict):
			fm = {}
		fm.setdefault(self.url, [])
		if self.mac not in fm[self.url]:
			fm[self.url].append(self.mac)
		set_cache("faultymac", fm, 12)

	def check(self):
		"""Prueft eine MAC am Portal. Reihenfolge: Handshake/Account -> Gruppen ->
		pruefen, ob Gruppen aus der automatischen Vorauswahl vorhanden sind ->
		erst dann Senderliste + Stream-Test. Rueckgabe:
		True | 'IP BLOCKED' | 'NETWORK' | 'No Channels' | 'ACCOUNT Infos Empty'
		| 'ACCOUNT Expired' | 'No Genres' | 'No Groups' | 'No Stream'"""
		try:
			account_info = self.get_account_info()
			if account_info == "IP BLOCKED":
				return "IP BLOCKED"
			if not account_info or not isinstance(account_info, dict):
				if self._net_error:
					return "NETWORK"
				setSetting("account_info", ""); self.last_reason = "keine Account-Infos"; return "ACCOUNT Infos Empty"
			log(account_info)
			phone = account_info.get("phone")
			if phone:
				try:
					expired = time.time() + 43200 > datetime.timestamp(parse(phone))
				except Exception:
					expired = False
				if expired:
					self._blacklist(); setSetting("account_info", ""); self.last_reason = "Account abgelaufen"; return "ACCOUNT Expired"
			setSetting("account_info", ",".join("%s:%s" % (k, v) for k, v in account_info.items()))

			# Gruppen ZUERST: eine MAC, deren Portal keine der automatisch
			# vorausgewaehlten (gespeicherten bzw. deutschsprachigen) Gruppen hat,
			# faellt hier raus - BEVOR die teure volle Senderliste geholt und ein
			# Stream getestet wird.
			g = self.genres()
			if g == "IP BLOCKED":
				return "IP BLOCKED"
			if not g:
				if self._net_error: return "NETWORK"
				self.last_reason = "keine Sendergruppen"; return "No Genres"

			active = _preselected_group_ids(g)
			if not active:
				# Keine der vorausgewaehlten Gruppen am Portal vorhanden -> fuer den
				# Nutzer nutzlos; MAC NICHT verbrennen, weiter mit der naechsten.
				log("Stalker check: keine der vorausgewaehlten Gruppen vorhanden")
				self.last_reason = "keine vorausgewaehlten Gruppen"
				return "No Groups"

			# Faellt channels() auf get_ordered_list zurueck, reicht fuer den Stream-Test
			# Seite 1 je Gruppe; den Rest laedt complete_stalker_groups() bei Bedarf nach.
			chans = self.channels(active, max_pages=1)
			if chans == "IP BLOCKED":
				return "IP BLOCKED"
			if not chans:
				if self._net_error:
					return "NETWORK"
				# Auch der Fallback liefert nichts -> MAC/Token ok, aber Portal
				# gedrosselt/ueberlastet. MAC NICHT verbrennen.
				log("Stalker check: Account ok, aber Senderliste leer (Portal gedrosselt?)")
				self.last_reason = "leere Senderliste (Portal gedrosselt?)"
				return "No Channels"

			# Stream-Test: bis zu 5 zufaellige Sender aus den vorausgewaehlten Gruppen
			# (genau die sieht und spielt der Nutzer; sonst alle Sender) - EINER muss
			# echte Daten liefern.
			# Login + Senderliste + Gruppen sind ok -> die MAC ist gueltig; scheitert nur
			# der Stream (Geo-/CDN-Sperre auf dieser IP), wird die MAC NICHT verbrannt.
			pool = [c for c in chans if str(c.get("tv_genre_id")) in active]
			if not pool:
				pool = chans
			stream_ok = False
			last_err = None
			for cmd in random.sample(pool, min(5, len(pool))):
				try:
					if not _portal_flag(cmd.get("use_http_tmp_link")) and not _portal_flag(cmd.get("use_load_balancing")):
						surl = cmd["cmd"].split()[-1]
					else:
						surl, _h = self.get_tv_stream_url(cmd)
					if not surl or surl == "IP BLOCKED":
						continue
					r = request("GET", surl, headers=self.stream_headers(), timeout=10, stream=True, retries=0)
					code = r.status_code
					body = next(r.iter_content(1), b"") if code < 400 else b""
					r.close()
					if code < 400 and body:
						stream_ok = True; break
					last_err = "HTTP %s" % code
				except Exception as e:
					last_err = e
					if _stalker_net_error(e) or self._net_error:
						return "NETWORK"
			if not stream_ok:
				log("Stalker check: Portal/Login ok, aber kein Test-Stream abspielbar (%s)" % repr(last_err)[:120])
				detail = last_err if isinstance(last_err, str) else (type(last_err).__name__ if last_err else "kein Stream")
				self.last_reason = "Stream nicht abspielbar (%s)" % detail
				return "No Stream"

			# Senderliste erst nach bestandenem Stream-Test cachen.
			set_cache("sta_channels", chans, _stalk_cache())
			if self.complete_groups is None:
				del_cache("sta_channels_groups")
			else:
				set_cache("sta_channels_groups", sorted(self.complete_groups), _stalk_cache())
			setSetting("portal_ok", "Status OK")
			return True
		except Exception as e:
			log(format_exc())
			if _stalker_net_error(e) or self._net_error:
				return "NETWORK"
			return "No Channels"

	def channels(self, genre_ids=None, max_pages=50):
		"""Senderliste per get_all_channels. Liefert das Portal dort nichts, Fallback
		wie die App beim Oeffnen einer Gruppe: get_ordered_list je Gruppe (genre_ids).
		Rueckgabe: Senderliste | 'IP BLOCKED'. Danach ist self.complete_groups None
		(vollstaendige Liste) bzw. die Menge der vollstaendig geladenen Gruppen."""
		self.complete_groups = None
		response = self.make_request_with_retries({"type": "itv", "action": "get_all_channels"}, retries=2, timeout=10)
		if response == "IP BLOCKED":
			return "IP BLOCKED"
		data = response.get("data") if isinstance(response, dict) else None
		if data:
			return [_chan_entry(a) for a in data]
		if not genre_ids or self._net_error:
			return []
		log("get_all_channels leer -> Fallback: Sender je Gruppe laden")
		return self._channels_by_genres(genre_ids, max_pages)

	def _channels_by_genres(self, genre_ids, max_pages=50):
		"""Sender je Gruppe per get_ordered_list, mit Seiten-Paginierung
		(p / total_items / max_page_items), hoechstens max_pages Seiten je Gruppe.
		Rueckgabe: Senderliste | 'IP BLOCKED'; self.complete_groups = Gruppen,
		deren letzte Seite erreicht wurde."""
		out = []
		seen = set()
		self.complete_groups = set()
		for gid in genre_ids:
			for page in range(1, max_pages + 1):
				resp = self.make_request_with_retries({
					"type": "itv", "action": "get_ordered_list",
					"genre": gid, "fav": "0", "sortby": "number", "p": str(page)
				}, retries=1, timeout=10)
				if resp == "IP BLOCKED":
					return "IP BLOCKED"
				if not isinstance(resp, dict):
					break
				data = resp.get("data") or []
				for a in data:
					if not isinstance(a, dict) or not a.get("name") or not a.get("cmd"):
						continue
					key = a.get("id") or a["cmd"]
					if key in seen:
						continue
					seen.add(key)
					out.append(_chan_entry(a, gid))
				try:
					total = int(resp.get("total_items") or 0)
					per = int(resp.get("max_page_items") or 0)
				except (TypeError, ValueError):
					total = per = 0
				if not data or per <= 0 or page * per >= total:
					self.complete_groups.add(gid)
					break
		log("Fallback get_ordered_list: %s Sender aus %s Gruppen geladen" % (len(out), len(genre_ids)))
		return out

	def get_tv_stream_url(self, channel):
		if isinstance(channel, dict):
			cmd = channel.get("cmd", "")
			create_link = _portal_flag(channel.get("use_http_tmp_link")) or _portal_flag(channel.get("use_load_balancing"))
		else:
			# Alte Cache-Einträge enthalten nur cmd. Das bisherige Verhalten bleibt
			# dafür erhalten, bis die Senderliste neu geladen wurde.
			cmd = channel
			create_link = True
		if create_link:
			resp = self.make_request_with_retries({"type": "itv", "action": "create_link", "cmd": cmd}, block_on_403=False)
			if resp == "IP BLOCKED":
				return None, self.stream_headers()
			cmd = resp["cmd"]
		return cmd.split()[-1], self.stream_headers()
				
def get_genres():
	titles, ids = [], []
	portal = StalkerPortal(get_cache_or_setting("stalkerurl"), get_cache_or_setting("mac"))
	gruppen = portal.genres(cached=True)
	if not isinstance(gruppen, dict) or not gruppen:
		log("Keine Stalker-Gruppen vom Portal erhalten")
		return []
	for title, groupid in  gruppen.items():
		titles.append(title.encode("utf-8", "ignore").decode("ascii", "ignore"))
		ids.append(groupid)
	chosen = _preselected_group_ids(gruppen)
	preselect = [index for index, groupid in enumerate(ids) if str(groupid) in chosen]
	indicies = selectDialog(titles, "Choose Groups", True, preselect)
	if indicies:
		group = [ids[i] for i in indicies]
		set_cache("stalker_groups", group)
		return group
	return []

def get_stalker_groups():
	"""Gespeicherte Gruppenauswahl laden; passt keine Gruppe zum aktuellen Portal,
	Auswahl verwerfen und ueber den Gruppen-Dialog neu abfragen."""
	cacheOk, chosen = get_cache("stalker_groups")
	if cacheOk and chosen:
		gOk, portal_genres = get_cache("sta_genres")
		if gOk and isinstance(portal_genres, dict) and portal_genres:
			if not (set(str(g) for g in chosen) & set(str(gid) for gid in portal_genres.values())):
				log("Gespeicherte Stalker-Gruppen passen nicht zum Portal -> verworfen")
				del_cache("stalker_groups")
				return get_genres()
		return chosen
	return get_genres()

def complete_stalker_groups(chan, genres):
	"""Stammt der Sender-Cache aus dem get_ordered_list-Fallback, enthaelt er nur
	vollstaendig geladene Gruppen (sta_channels_groups). Angefragte Gruppen, die
	fehlen, werden hier nachgeladen und der Cache ergaenzt."""
	cacheOk, loaded = get_cache("sta_channels_groups")
	if not cacheOk or loaded is None:
		return chan
	loaded = set(str(g) for g in loaded)
	missing = set(str(g) for g in genres) - loaded
	if not missing:
		return chan
	portal = StalkerPortal(get_cache_or_setting("stalkerurl"), get_cache_or_setting("mac"))
	more = portal._channels_by_genres(sorted(missing))
	if not isinstance(more, list):
		return chan
	ttl = _stalk_cache()
	if more:
		# Nur Gruppen ersetzen, fuer die wirklich Sender kamen - schlaegt eine Gruppe
		# fehl, bleiben ihre bisherigen (Seite-1-)Sender erhalten.
		got = set(str(c.get("tv_genre_id")) for c in more)
		chan = [c for c in chan if str(c.get("tv_genre_id")) not in got] + more
		set_cache("sta_channels", chan, ttl)
	# Alle angefragten Gruppen als geladen merken (auch fehlgeschlagene oder ueber
	# dem Seitenlimit), sonst wuerden sie bei jedem Oeffnen neu abgefragt. Ein neuer
	# Versuch folgt, wenn der Cache abgelaufen ist.
	set_cache("sta_channels_groups", sorted(loaded | missing), ttl)
	return chan

def get_maclists():
	cacheOk, maclists = get_cache("maclists")
	if not cacheOk: 
		maclists = request_json("GET", "https://github.com/michaz1988/michaz1988.github.io/releases/latest/download/maclist.json", timeout=10, retries=1)
		set_cache("maclists", maclists, 1)
	return maclists

def choose_portal():
	maclists = get_maclists()
	a, b, c = [], [], []
	for key, value in maclists.items():
		a.append(key)
		b.append(value)
		c.append("%s, %s mac" % (urlsplit(key).hostname, len(value)))
	indicies = selectDialog(c, "Stalkerurl auswählen")
	if indicies >=0: check_portal(a[indicies], b[indicies])

def new_mac(silent=False):
	log("Getting New Mac")
	url = get_cache_or_setting("stalkerurl")
	maclists = get_maclists()
	maclist = maclists.get(url)
	if not maclist:
		log("Keine MAC-Liste für URL: %s" % url)
		return False
	return check_portal(url, maclist, silent)
	
def _stalker_pace():
	"""Sekunden Pause zwischen Portal-Anfragen, damit das Portal nicht drosselt. Leer = 2."""
	try:
		return max(0.0, float(getSetting("stalker_pace")))
	except (TypeError, ValueError):
		return 2.0

def _probe_endpoint(url, mac, endpoint):
	try:
		return StalkerPortal(url, mac, persist=False, endpoint=endpoint).probe_handshake()
	except Exception as exc:
		return "NETWORK" if _stalker_net_error(exc) else "INVALID"

def _portal_c_root(url):
	"""Normalisiert die Portal-URL auf die /c/-Clientwurzel, wie es der Player
	'IPTV Stalker' tut: Schema ergaenzen, Schraegstriche bereinigen, /stalker_portal
	beruecksichtigen."""
	u = str(url).strip()
	if not u.lower().startswith(("http://", "https://")):
		u = "http://" + u.split("//", 1)[-1]
	u = u.rstrip("/")
	low = u.lower()
	if low.endswith("/c"):
		return u + "/"
	if "/stalker_portal/c" in low:
		return u + "/"
	if "/stalker_portal" in low:
		return u + "/c/"
	if low.endswith("/c/"):
		return u + "/"
	return u + "/c/"

def _endpoint_from_portal_js(c_root, headers=None):
	"""Liest - wie 'IPTV Stalker' - die Lade-Adresse aus der Portal-Seite:
	xpcom.common.js bzw. common.js enthaelt die ajax_loader-Definition.
	Rueckgabe (endpoint, reason):
	  endpoint = vollstaendige URL oder None
	  reason   = 'OK' (Adresse gelesen) | 'BLOCKED' | 'NETWORK' (Host tot) |
	             'NOFILE' (erreichbar, aber JS fehlt/unbekannt)"""
	base = _portal_base(c_root)
	path = urlparse(c_root).path
	if not path.endswith("/"):
		path += "/"
	# Nur xpcom.common.js: das ist die Standarddatei des Stalker/Ministra-Clients.
	try:
		r = request("GET", base + path + "xpcom.common.js", headers=headers, timeout=5, retries=0)
	except Exception as exc:
		# Transportfehler kann auch bei lebendem Host auftreten (JS langsam/gesperrt,
		# /portal.php aber erreichbar) -> nicht als tot werten, Aufrufer prueft /portal.php.
		log("Portal-JS nicht erreichbar: %s" % repr(exc)[:120])
		return None, "NETWORK"
	code = getattr(r, "status_code", 0)
	text = getattr(r, "text", "") or ""
	if code == 403 or "IP adresiniz engellenmistir." in text:
		return None, "BLOCKED"
	if code != 200 or not text:
		return None, "NOFILE"
	m = _AJAX_LOADER_RE.search(text)
	if not m:
		return None, "NOFILE"
	suffix = m.group(1).strip()
	if suffix.lower().startswith(("http://", "https://")):
		ep = suffix
	elif suffix.startswith("/"):
		ep = base + suffix
	else:
		ep = base + path + suffix
	log("Stalker-Lade-Adresse aus xpcom.common.js gelesen: %s" % ep)
	return ep, "OK"

def discover_endpoint(url, maclist, prog=None):
	"""Ermittelt die Lade-Adresse wie der Player 'IPTV Stalker': die Portal-URL
	auf die /c/-Clientwurzel normalisieren und die ajax_loader-Zeile aus der
	portaleigenen xpcom.common.js lesen; genau diese Adresse (fast immer
	/portal.php) ist massgeblich. Laesst sich die JS nicht lesen, wird nur noch
	/portal.php versucht - das nennt jede bekannte Portal-JS. Andere Pfade
	(/server/load.php, /stalker_portal/...) helfen erfahrungsgemaess nie und
	entfallen. Die Adresse wird per Handshake geprueft.
	Rueckgabe: Endpoint-URL | 'IP BLOCKED' | 'NETWORK' | None."""
	base = _portal_base(url)
	mac = maclist[0] if maclist else "00:1A:79:00:00:00"
	c_root = _portal_c_root(url)
	headers = StalkerPortal(url, mac, persist=False, endpoint=base + "/portal.php").headers

	if prog is not None:
		prog.update(3, "Lese Portal-Adresse\n%s" % c_root)
	ep, reason = _endpoint_from_portal_js(c_root, headers)
	ep_from_js = bool(ep)
	if not ep:
		if reason == "BLOCKED":
			return "IP BLOCKED"
		# JS liefert keine Adresse (fehlt, unbekannt oder Timeout). Ein JS-Timeout
		# heisst nicht, dass der Host tot ist - /portal.php kann trotzdem antworten.
		# Daher der einzige Versuch: /portal.php (das nennt jede bekannte Portal-JS).
		ep = base + "/portal.php"
	if monitor.abortRequested():
		return None

	if prog is not None:
		prog.update(10, "Pruefe Portal-Adresse\n%s" % ep)
	status = _probe_endpoint(url, mac, ep)
	if status == "BLOCKED":
		return "IP BLOCKED"
	# OK, oder: Adresse stammt aus der Portal-JS und ist damit massgeblich, auch
	# wenn diese eine MAC (noch) kein Token liefert.
	if status == "OK" or (ep_from_js and status == "INVALID"):
		set_cache({"id": "stalker_endpoint", "url": url}, ep, 24)
		log("Stalker-Lade-Adresse bestaetigt: %s" % ep)
		return ep
	if status == "NETWORK":
		log("Stalker-Host nicht erreichbar: %s" % base)
		return "NETWORK"
	# erreichbar, aber kein Token und keine Adresse aus der Portal-JS -> unbrauchbar
	log("Portal nennt keine nutzbare Lade-Adresse: %s" % url)
	return None

def check_portal(url, maclist, silent=False):
	cacheOk, faultymac = get_cache("faultymac")
	if not cacheOk or not isinstance(faultymac, dict): faultymac = {}
	faultymaclist = list(faultymac.get(url, []))
	cacheOk, vav = get_cache("stalkerurl")
	if cacheOk and vav != url: del_cache("stalker_groups")
	set_cache("stalkerurl", url)
	setSetting("stalkerurl", url)
	for key in ("sta_channels", "sta_channels_groups", "sta_genres"):
		del_cache(key)
	if silent == False:
		progress.create("TESTE STALKER MAC ADRESSEN", "Pruefe Mac Adressen ...")
	setSetting("portal_ok", "Teste Portal-Adresse ...")
	# Zuerst die Stalker-Adresse pruefen: passenden Portal-Pfad aus der Liste finden.
	# Ein Treffer wird gecacht, danach nutzen alle StalkerPortal-Instanzen diesen Pfad.
	del_cache({"id": "stalker_endpoint", "url": url})
	endpoint = discover_endpoint(url, maclist, prog=(None if silent else progress))
	if endpoint == "IP BLOCKED":
		if silent == False: progress.close()
		dialog.notification("VAVOO.TO", "IP BLOCKED - anderes Portal waehlen, Stalker deaktiviert", xbmcgui.NOTIFICATION_ERROR, 3000)
		_set_blocked()
		return False
	if endpoint == "NETWORK":
		if silent == False:
			progress.close()
			dialog.notification("VAVOO.TO", "Stalker-Portal nicht erreichbar - Netzwerk pruefen", xbmcgui.NOTIFICATION_WARNING, 3000)
		setSetting("portal_ok", "Portal nicht erreichbar")
		return False
	setSetting("portal_ok", "Teste Mac Adressen ...")
	try:
		budget = max(1, int(getSetting("stalker_retry")))
	except (TypeError, ValueError):
		budget = 10
	# Jede vollstaendig getestete MAC zaehlt, egal woran sie scheitert: die Einstellung ist die Obergrenze.
	budget = min(len(maclist), budget)

	tried = set(faultymaclist)
	pace = _stalker_pace()
	checks = 0
	reason = ""
	REASON_FALLBACK = {"No Stream": "Stream nicht abspielbar", "No Channels": "leere Senderliste", "No Genres": "keine Sendergruppen", "No Groups": "keine vorausgewaehlten Gruppen", "ACCOUNT Expired": "Account abgelaufen", "ACCOUNT Infos Empty": "keine Account-Infos"}
	# Weiche Fehler: MAC/Login ok, aber das Portal liefert nicht -> MAC NICHT verbrennen.
	# Meldung, wenn ALLE weichen Fehler denselben Grund haben (sonst: kein Stream).
	SOFT_MSG = {
		"No Stream": "Login ok - kein Stream abspielbar (Geo/IP/Portal)",
		"No Channels": "Login ok - Portal liefert keine Senderliste (ueberlastet?)",
		"No Groups": "Login ok - keine der vorausgewaehlten Gruppen am Portal",
	}
	soft = []    # (mac, chk)
	saw_expired = False

	# MACs streng nacheinander voll pruefen - KEINE parallele Vorpruefung mehr:
	# die mehreren gleichzeitigen Handshakes brachten manche Portale dazu, die IP
	# zu sperren. Zwischen den Pruefungen liegt die Pause (pace) gegen Drosselung.
	pool = [m for m in maclist if m not in tried]
	random.shuffle(pool)
	for mac in pool:
		if checks >= budget or monitor.abortRequested():
			break
		if silent == False and progress.iscanceled():
			progress.close(); return False
		checks += 1
		if silent == False:
			detail = ("\nvorige MAC: %s" % reason) if reason else ""
			progress.update(min(99, int(checks * 100 / max(budget, 1))), "Teste MAC %s/%s\n%s%s" % (checks, budget, mac, detail))
		setSetting("portal_ok", "Teste MAC %s/%s%s" % (checks, budget, (" - zuvor: %s" % reason) if reason else ""))
		setSetting("mac", mac)
		set_cache("mac", mac)
		if checks > 1 and pace and monitor.waitForAbort(pace):
			break
		portal = StalkerPortal(url, mac)
		chk = portal.check()
		if chk == True:
			if silent == False: progress.close()
			execute("Container.Refresh")
			return True
		if chk == "IP BLOCKED":
			if silent == False: progress.close()
			dialog.notification("VAVOO.TO", "IP BLOCKED - anderes Portal waehlen, Stalker deaktiviert", xbmcgui.NOTIFICATION_ERROR, 3000)
			return False
		if chk == "NETWORK":
			if silent == False:
				progress.close()
				dialog.notification("VAVOO.TO", "Stalker-Portal nicht erreichbar", xbmcgui.NOTIFICATION_WARNING, 3000)
			setSetting("portal_ok", "Portal nicht erreichbar")
			return False
		reason = portal.last_reason or REASON_FALLBACK.get(chk, chk)
		if chk == "ACCOUNT Expired":
			saw_expired = True
		if chk in SOFT_MSG:
			soft.append((mac, chk))
			if chk == "No Groups" and sum(1 for _, c in soft if c == "No Groups") >= 3:
				# Die Gruppen haengen meist am Portal, teils aber am Tarif der MAC ->
				# erst nach 3 MACs ohne passende Gruppen abbrechen.
				break
			if silent == False:
				progress.update(min(99, int(checks * 100 / max(budget, 1))), "Login ok - weiter: %s  %s/%s" % (reason, checks, budget))
			continue
		# No Genres / ACCOUNT Expired / ACCOUNT Infos Empty (check() hat ggf. schon geblacklistet)
		if mac not in faultymaclist:
			faultymaclist.append(mac)
		faultymac[url] = faultymaclist
		set_cache("faultymac", faultymac, 12)

	if silent == False: progress.close()
	execute("Container.Refresh")
	if soft:
		setSetting("mac", soft[0][0])
		set_cache("mac", soft[0][0])
		kinds = set(c for _, c in soft)
		msg = SOFT_MSG[kinds.pop() if len(kinds) == 1 else "No Stream"]
		setSetting("portal_ok", msg)
		if silent == False:
			dialog.notification("VAVOO.TO", msg, xbmcgui.NOTIFICATION_WARNING, 4000)
	elif saw_expired:
		setSetting("portal_ok", "Nur abgelaufene Mac Adressen")
	else:
		setSetting("portal_ok", "Keine gueltige Mac")
	log("check_portal: keine funktionierende Mac (checks=%s no_stream=%s)" % (checks, len(soft)))
	return False

