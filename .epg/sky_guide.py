#!/usr/bin/env python3
"""Erzeuge einen XMLTV-Guide aus den offenen Sky-Go-EPG- und Bild-APIs.

Oben nur IDS und DAYS anpassen, dann:  python3 sky_guide.py
Senderliste mit allen IDs anzeigen:     python3 sky_guide.py --list
"""

# ===================== HIER EINSTELLEN =====================
# Sender-IDs (Feld "sid" aus der Senderliste, siehe --list):
IDS = ["142", "147", "105", "114"]

# Anzahl Tage ab heute (1 = nur heute):
DAYS = 3

# Ausgabedatei:
OUTPUT = "sky_guide.xml"

# Region (für die Senderliste): bouquet/subBouquet und Territory.
# DE und AT nutzen laut Sky-Go-Konfiguration defaultBouquet 4, subBouquet 0.
BOUQUET, SUBBOUQUET = 4, 0
TERRITORY = "DE"

# Programm-Bilder als <icon> einbetten.
# IMAGE_TYPE: "cover" (Poster bis 2160x2880), "16-9" (Szenenbild bis 1920x1080)
# oder "background" (1920x1080). IMAGE_WIDTH = 0 liefert das unskalierte Original.
INCLUDE_IMAGES = True
IMAGE_TYPE = "cover"
IMAGE_WIDTH = 0

# Sender-Logos: Primär direkt vom Sky-Imageservice (de.imageservice.sky.com/logo/).
# LOGO_MODE: "LOGO_NON_PADDED" (beschnittenes Original-PNG ohne Seitenränder) oder
# "LOGO_PADDED" (2000x411-Canvas mit transparentem Rand).
# LOGO_SIZE = None lädt das unskalierte Original in maximaler Auflösung, optional (Breite, Höhe).
LOGO_MODE = "LOGO_NON_PADDED"
LOGO_SIZE = None
VERIFY_SKY_LOGOS = True

# Detail-Anreicherung aller Sendungen über entity.de.search.sky.com:
# Episodentitel, volle Beschreibung, Serienbeschreibung und Originalsprache.
ENRICH_ENTITY_SEARCH = True
ENRICH_WORKERS = 16

# HD-/Regional-Varianten ohne eigenes Sky-Logo nutzen das offizielle Sky-Master-PNG des Hauptsenders:
SKY_LOGO_ALIASES = {
	"9138": ("38", "HGTV"),
	"1118": ("1108", "WELT HD"),
	"7510": ("1424", "RTL"),
	"5002": ("2601", "K-TV"),
	"1107": ("3106", "Shop LC"),
	"6915": ("6915", "TV5MONDE EUROPE"),
}
# ==========================================================

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape, quoteattr

import requests

FALCON_BASE = "https://atlantis.epgsky.com"
HAWK_LINEAR_BASE = "https://awk.epgsky.com/hawk/linear"
HAWK_BATCH_SIZE = 20
SKY_LOGO_BASE = "https://de.imageservice.sky.com/logo"
IMAGE_BASE = "https://de.imageservice.sky.com/pd-image"
ENTITY_SEARCH_BASE = "https://entity.de.search.sky.com"
# Live-Sport (services.waysToWatch.liveSportsUrl der Sky-Go-Konfiguration), maximal 255 Treffer je Seite.
LIVE_SPORT_GENRE = "sch:1dada770-673d-3368-84ae-281e83c87900"
LIVE_SPORT_PAGE_SIZE = 255
SPORT_GENRE = 4

# Sky-Sendergenre (Feld "sg" in /services) aus features.tvguide.filterGenres.
SERVICE_GENRES = {
	2: "Serien",
	3: "Sport",
	4: "Filme",
	5: "Dokus",
	6: "Kids",
	7: "Musik",
	8: "News & Intl.",
	9: "Regional",
	10: "Marktplatz",
	12: "Unterhaltung",
}

# Sky-Hauptgenre (Feld "eg"). Bei eg == 1 trennt esg in (5, 8) Serien von Spielfilmen.
EVENT_GENRES = {
	0: "Kinder",
	2: "Dokumentation",
	3: "Show & Unterhaltung",
	4: "Sport",
	5: "Kinder",
	6: "Musik",
	7: "Musik",
	8: "Dokumentation",
	9: "Dokumentation",
	10: "Kinder",
}

SERIES_SUBGENRES = {5, 8}

AUDIO_STEREO_MAP = {
	"DD": "dolby digital",
	"DS": "surround",
	"S": "stereo",
}

# Sky kennzeichnet eigene Live-Übertragungen im Titel, z. B. "Live NBA: ...".
RE_LIVE_TITLE = re.compile(r"live\s", re.I)

# Sky-Synopsis-Muster für Episodentitel und abschließende Produktions-/Cast-Angaben.
RE_EPISODE_PREFIX = re.compile(r"^(.+?)\s+-\s+\d+\.\s*Staffel,\s*Folge\s*\d+:\s*(.+)$", re.S)
RE_TRAILING_META = re.compile(
	r"(?:(?P<dur1>\d+)\s*Min\.\s+)?"
	r"(?P<country>[A-Z]{1,4}(?:/[A-Z]{1,4}){0,5})\s+(?P<year>(?:19|20)\d{2})\.\s*"
	r"(?:(?P<dur2>\d+)\s*Min\.\s+)?"
	r"(?:Von\s+(?P<dir>[^.]+?)(?:,\s*mit\s+(?P<cast>[^.]+?))?\.\s*)?"
	r"(?:Ab\s+\d+\s+Jahren\.?\s*)?$"
)


def build_headers(territory=TERRITORY):
	return {
		"x-skyott-provider": "SKY",
		"x-skyott-proposition": "SKYQ",
		"x-skyott-territory": territory,
		"x-skyott-device": "MOBILE",
		"x-skyott-platform": "ANDROID",
		"x-skyott-language": "de",
		"User-Agent": "okhttp/4.12.0",
	}


def sky_slug(value):
	"""Normalisiert IDs/Sendernamen wie Sky Go (entfernt alles außerhalb ASCII [a-z0-9], inkl. Umlaute)."""
	return re.sub(r"[^a-z0-9]", "", str(value).lower())


def sky_channel_logo_url(sid, channel_name, logo_mode=LOGO_MODE, logo_size=LOGO_SIZE):
	alias_sid, alias_name = SKY_LOGO_ALIASES.get(str(sid), (str(sid), channel_name))
	url = f"{SKY_LOGO_BASE}/skychb_{sky_slug(alias_sid)}{sky_slug(alias_name)}/{logo_mode}"
	if logo_size:
		url = f"{url}/{int(logo_size[0])}/{int(logo_size[1])}"
	return url


def programme_image_url(programme_uuid, image_type=IMAGE_TYPE, image_width=IMAGE_WIDTH):
	url = f"{IMAGE_BASE}/{programme_uuid}/{image_type}"
	if image_width and int(image_width) > 0:
		url = f"{url}/{int(image_width)}"
	return url


def get_json(session, url, headers, attempts=4, timeout=30):
	"""GET mit JSON und exponentiellem Backoff (2s, 4s, 8s) bei 5xx/429/Netzfehlern."""
	error = None
	for attempt in range(attempts):
		try:
			r = session.get(url, headers=headers, timeout=timeout)
			r.raise_for_status()
			return r.json()
		except (requests.RequestException, ValueError) as exc:
			error = exc
			status = getattr(getattr(exc, "response", None), "status_code", None)
			if status is not None and 400 <= status < 500 and status != 429:
				break
			if attempt + 1 < attempts:
				time.sleep(2 ** (attempt + 1))
	raise RuntimeError("Abruf fehlgeschlagen fuer %s: %s" % (url, error))


def fetch_services(session, headers, bouquet=BOUQUET, sub_bouquet=SUBBOUQUET):
	"""Komplette Senderliste der Region: {sid: {"name", "num", "format", "service_genre"}}."""
	try:
		data = get_json(session, f"{FALCON_BASE}/as/services/{bouquet}/{sub_bouquet}", headers)
	except RuntimeError:
		data = get_json(session, f"{HAWK_LINEAR_BASE}/services/{bouquet}/{sub_bouquet}", headers)
	out = {}
	for s in data.get("services", []):
		sid = str(s.get("sid"))
		out[sid] = {
			"name": s.get("t") or sid,
			"num": s.get("c") or "",
			"format": (s.get("sf") or "").upper(),
			"service_genre": s.get("sg"),
		}
	# Bouquet 8/0 enthält einzelne Sender (z. B. 8014 zdf_neo), die in 4/0 fehlen.
	if bouquet == 4 and sub_bouquet == 0:
		try:
			extra = get_json(session, f"{FALCON_BASE}/as/services/8/0", headers)
			for s in extra.get("services", []):
				sid = str(s.get("sid"))
				if sid not in out:
					out[sid] = {
						"name": s.get("t") or sid,
						"num": s.get("c") or "",
						"format": (s.get("sf") or "").upper(),
						"service_genre": s.get("sg"),
					}
		except RuntimeError:
			pass
	return out


def check_url_available(session, url, timeout=10):
	try:
		r = session.head(url, timeout=timeout)
		if r.status_code == 405:
			with session.get(url, stream=True, timeout=timeout) as g:
				return g.status_code == 200
		return r.status_code == 200
	except requests.RequestException:
		return False


def resolve_channel_logos(session, ids, services):
	"""Ermittelt je sid das unskalierte Sky-Master-PNG über de.imageservice.sky.com/logo/."""
	resolved = {}
	to_check = []
	for sid in ids:
		sid_str = str(sid)
		info = services.get(sid_str)
		if not info:
			continue
		url = sky_channel_logo_url(sid_str, info["name"])
		if VERIFY_SKY_LOGOS:
			to_check.append((sid_str, url))
		else:
			resolved[sid_str] = url

	if to_check:
		def _verify(item):
			sid_str, url = item
			return sid_str, url, check_url_available(session, url)

		with ThreadPoolExecutor(max_workers=min(16, len(to_check))) as pool:
			for sid_str, url, ok in pool.map(_verify, to_check):
				if ok:
					resolved[sid_str] = url
	return resolved


def fetch_single_schedule(session, headers, sid, day):
	url = f"{FALCON_BASE}/as/schedule/{day.strftime('%Y%m%d')}/{sid}"
	try:
		data = get_json(session, url, headers)
	except RuntimeError:
		return []
	events = []
	for block in data.get("schedule", []):
		events.extend(block.get("events", []))
	return events


def fetch_schedules(session, headers, ids, day_list):
	"""Lädt Tages-Schedules gebündelt über Hawk Linear (bis 20 Sender/Request) mit Falcon-Fallback."""
	str_ids = [str(sid) for sid in ids]
	batches = [str_ids[i:i + HAWK_BATCH_SIZE] for i in range(0, len(str_ids), HAWK_BATCH_SIZE)]
	tasks = [(day, batch) for day in day_list for batch in batches]

	raw_by_sid = {sid: [] for sid in str_ids}

	def _fetch_batch(task):
		day, batch = task
		url = f"{HAWK_LINEAR_BASE}/schedule/{day.strftime('%Y%m%d')}/{','.join(batch)}"
		try:
			data = get_json(session, url, headers)
			result = {}
			for block in data.get("schedule", []):
				bsid = str(block.get("sid") or "")
				if bsid:
					result.setdefault(bsid, []).extend(block.get("events", []))
			return result
		except RuntimeError:
			fallback = {}
			for sid in batch:
				fallback[sid] = fetch_single_schedule(session, headers, sid, day)
			return fallback

	with ThreadPoolExecutor(max_workers=min(8, max(1, len(tasks)))) as pool:
		for batch_result in pool.map(_fetch_batch, tasks):
			for sid, evs in batch_result.items():
				if sid in raw_by_sid:
					raw_by_sid[sid].extend(evs)

	events_by_sid = {}
	for sid in str_ids:
		seen = set()
		events = []
		for e in raw_by_sid[sid]:
			st = e.get("st")
			if st is None or st in seen:
				continue
			seen.add(st)
			events.append(e)
		events.sort(key=lambda e: int(e["st"]))
		events_by_sid[sid] = events
	return events_by_sid


def event_category(eg, esg, service_genre=None):
	if eg == 1:
		return "Serie" if esg in SERIES_SUBGENRES else "Spielfilm"
	genre = EVENT_GENRES.get(eg)
	if genre:
		return genre
	return SERVICE_GENRES.get(service_genre)


def parse_synopsis_metadata(title, sy, has_episode_nums):
	"""Extrahiert Episodentitel, Land, Jahr sowie Regie/Cast aus Skys standardisierter Synopsis."""
	meta = {"subtitle": "", "country": "", "year": "", "directors": [], "actors": []}
	if not sy:
		return meta
	text = str(sy).strip()
	if has_episode_nums:
		m_ep = RE_EPISODE_PREFIX.match(text)
		if m_ep:
			cand = m_ep.group(1).strip()
			if cand and cand.lower() != str(title or "").strip().lower():
				meta["subtitle"] = cand
	m_meta = RE_TRAILING_META.search(text)
	if m_meta:
		meta["country"] = m_meta.group("country") or ""
		meta["year"] = m_meta.group("year") or ""
		if m_meta.group("dir"):
			meta["directors"] = [n.strip() for n in m_meta.group("dir").split(",") if n.strip()]
		if m_meta.group("cast"):
			meta["actors"] = [n.strip() for n in m_meta.group("cast").split(",") if n.strip()]
	return meta


def enrich_from_entity_search(session, headers, events_by_sid, bouquet=BOUQUET, sub_bouquet=SUBBOUQUET):
	"""Fragt die Details jeder Sendung (je programmeuuid einmal) bei entity.de.search.sky.com ab."""
	uuids = sorted({e["programmeuuid"] for evs in events_by_sid.values() for e in evs if e.get("programmeuuid")})
	if not uuids:
		return {}

	def _fetch_entity(puuid):
		url = (
			f"{ENTITY_SEARCH_BASE}/entity/search/v1/skygo/home/{bouquet}/{sub_bouquet}"
			f"/skyq/programme/{puuid}?src=svod&src=cup&src=ott&src=linear&order=start&page=1"
		)
		try:
			data = get_json(session, url, headers, attempts=2, timeout=15)
			progs = data.get("programmes") or []
			return puuid, (progs[0] if progs else {})
		except RuntimeError:
			return puuid, None

	details = {}
	with ThreadPoolExecutor(max_workers=ENRICH_WORKERS) as pool:
		# Erst eine Stichprobe: ist der Dienst nicht erreichbar, nicht tausende Male warten.
		probe = list(pool.map(_fetch_entity, uuids[:40]))
		if all(prog is None for _, prog in probe):
			print("Detail-Dienst nicht erreichbar, Guide ohne Anreicherung", file=sys.stderr)
			return {}
		results = probe + list(pool.map(_fetch_entity, uuids[40:]))
	for puuid, prog in results:
		if prog:
			details[puuid] = prog
	failed = sum(prog is None for _, prog in results)
	print(f"Details: {len(details)} von {len(uuids)} Sendungen gefunden, {failed} Fehler", file=sys.stderr)
	return details


def fetch_live_sport(session, headers, bouquet=BOUQUET, sub_bouquet=SUBBOUQUET):
	"""Kommende Live-Sport-Ausstrahlungen als {(sid, Startzeit)}; Wiederholungen sind nicht enthalten."""
	start = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
	live = set()
	page = received = 0
	while True:
		page += 1
		# Das Leerzeichen in "live sport" muss als %20 kodiert sein, mit "+" bleibt die Antwort leer.
		url = (
			f"{ENTITY_SEARCH_BASE}/entity/search/v1/skygo/sports-home-genre/{bouquet}/{sub_bouquet}"
			f"/skyq/genre/{LIVE_SPORT_GENRE}?order=start&tag=live%20sport&page={page}"
			f"&limit={LIVE_SPORT_PAGE_SIZE}&start={start}&src=linear"
		)
		try:
			data = get_json(session, url, headers, attempts=3, timeout=30)
		except RuntimeError as exc:
			print(f"Live-Sport nicht vollständig abrufbar: {exc}", file=sys.stderr)
			break
		programmes = data.get("programmes") or []
		received += len(programmes)
		for prog in programmes:
			for airing in (prog.get("waystowatch") or {}).get("linear") or []:
				if airing.get("sid") is not None and airing.get("st") is not None:
					live.add((str(airing["sid"]), int(airing["st"])))
		if not programmes or received >= int(data.get("tc") or 0):
			break
	print(f"Live-Sport: {len(live)} Ausstrahlungen", file=sys.stderr)
	return live


def is_live(event, sid, live_sport):
	"""Live laut Sky-Live-Sport-Liste oder (auch für laufende/vergangene Sendungen) laut Sport-Titel."""
	if (str(sid), int(event["st"])) in live_sport:
		return True
	return event.get("eg") == SPORT_GENRE and bool(RE_LIVE_TITLE.match(str(event.get("t") or "")))


def xmltv_time(unix_seconds):
	return datetime.fromtimestamp(int(unix_seconds), timezone.utc).strftime("%Y%m%d%H%M%S")


def build(ids, days, territory=TERRITORY, image_type=IMAGE_TYPE, image_width=IMAGE_WIDTH, enrich=ENRICH_ENTITY_SEARCH,
		xmltv_ids=None, names=None, past_days=0):
	"""xmltv_ids/names: je Sky-sid abweichende XMLTV-ID bzw. Anzeigename; past_days: Tage vor heute."""
	xmltv_ids = xmltv_ids or {}
	names = names or {}
	headers = build_headers(territory)
	session = requests.Session()
	services = fetch_services(session, headers)
	logos = resolve_channel_logos(session, ids, services)

	now = datetime.now(timezone.utc)
	day_list = [now + timedelta(days=i) for i in range(-past_days, days)]
	events_by_sid = fetch_schedules(session, headers, ids, day_list)
	entity_details = enrich_from_entity_search(session, headers, events_by_sid) if enrich else {}
	live_sport = fetch_live_sport(session, headers)

	lines = ['<?xml version="1.0" encoding="UTF-8" ?>\n<!DOCTYPE tv SYSTEM "xmltv.dtd">\n']
	lines.append('<tv generator-info-name="sky_guide.py" source-info-name="awk.epgsky.com">\n')

	# Senderliste
	for sid in ids:
		sid_str = str(sid)
		info = services.get(sid_str, {"name": sid_str, "num": "", "format": "", "service_genre": None})
		name = escape(str(names.get(sid_str) or info["name"]))
		lines.append(f'\t<channel id={quoteattr(xmltv_ids.get(sid_str, sid_str))}>\n')
		lines.append(f'\t\t<display-name lang="de">{name}</display-name>\n')
		if info["num"]:
			lines.append(f'\t\t<display-name>{escape(str(info["num"]))}</display-name>\n')
		logo = logos.get(sid_str)
		if logo:
			lines.append(f'\t\t<icon src={quoteattr(str(logo))} />\n')
		lines.append('\t</channel>\n')

	# Programme je Sender/Tag, dedupliziert nach Startzeit, in xmltv.dtd-Reihenfolge
	total = 0
	for sid in ids:
		sid_str = str(sid)
		events = events_by_sid.get(sid_str, [])
		svc_info = services.get(sid_str, {"name": sid_str, "service_genre": None})
		name = svc_info.get("name", sid_str)
		svc_genre = svc_info.get("service_genre")

		for idx, e in enumerate(events):
			st = int(e["st"])
			dur = int(e.get("d") or 0)
			if dur <= 0:
				if idx + 1 < len(events) and int(events[idx + 1]["st"]) > st:
					dur = int(events[idx + 1]["st"]) - st
				else:
					dur = 60
			total += 1
			start = xmltv_time(st)
			stop = xmltv_time(st + dur)
			title_raw = str(e.get("t") or "")
			sy_raw = str(e.get("sy") or "")
			season = e.get("seasonnumber")
			episode = e.get("episodenumber")
			has_ep = bool(season or episode or e.get("seriesuuid"))
			meta = parse_synopsis_metadata(title_raw, sy_raw, has_ep)

			# Ergänzung aus entity.de.search.sky.com
			series_sy = language = ""
			puuid = e.get("programmeuuid")
			if puuid and puuid in entity_details:
				ent = entity_details[puuid]
				ent_title = str(ent.get("t") or "").strip()
				if not meta["subtitle"] and ent.get("seriestitle") and ent_title and ent_title.lower() != title_raw.strip().lower():
					meta["subtitle"] = ent_title
				ent_sy = str(ent.get("sy") or "").strip()
				if sy_raw.rstrip().endswith("...") and len(ent_sy) > len(sy_raw.split(" - ", 1)[-1]):
					sy_raw = ent_sy
				series_sy = str(ent.get("seriessynopsis") or "").strip()
				if series_sy and series_sy in sy_raw:
					series_sy = ""
				language = str(ent.get("mainOriginalLanguage") or "").split("-")[0]

			lines.append(f'\t<programme start="{start} +0000" stop="{stop} +0000" channel={quoteattr(xmltv_ids.get(sid_str, sid_str))}>\n')
			lines.append(f'\t\t<title lang="de">{escape(title_raw)}</title>\n')
			if meta["subtitle"]:
				lines.append(f'\t\t<sub-title lang="de">{escape(meta["subtitle"])}</sub-title>\n')
			live = is_live(e, sid_str, live_sport)
			desc = sy_raw
			if series_sy:
				desc = f"{sy_raw}\n\nÜber die Serie: {series_sy}".strip()
			if live:
				desc = f"LIVE\n{desc}".strip()
			if desc:
				lines.append(f'\t\t<desc lang="de">{escape(desc)}</desc>\n')
			if meta["directors"] or meta["actors"]:
				lines.append('\t\t<credits>\n')
				for director in meta["directors"]:
					lines.append(f'\t\t\t<director>{escape(director)}</director>\n')
				for actor in meta["actors"]:
					lines.append(f'\t\t\t<actor>{escape(actor)}</actor>\n')
				lines.append('\t\t</credits>\n')
			if meta["year"]:
				lines.append(f'\t\t<date>{escape(meta["year"])}</date>\n')
			genre = event_category(e.get("eg"), e.get("esg"), svc_genre)
			if genre:
				lines.append(f'\t\t<category lang="de">{escape(genre)}</category>\n')
			if live:
				lines.append('\t\t<category lang="de">Live</category>\n')
			if language:
				lines.append(f'\t\t<orig-language>{escape(language)}</orig-language>\n')
			if INCLUDE_IMAGES and puuid:
				img = programme_image_url(puuid, image_type=image_type, image_width=image_width)
				lines.append(f'\t\t<icon src={quoteattr(img)} />\n')
			if meta["country"]:
				lines.append(f'\t\t<country>{escape(meta["country"])}</country>\n')
			if season or episode:
				s_str = f"S{season}" if season else ""
				ep_str = f"E{episode}" if episode else ""
				lines.append(f'\t\t<episode-num system="onscreen">{escape((s_str + " " + ep_str).strip())}</episode-num>\n')
				if isinstance(season, int) and 0 < season < 1900 and isinstance(episode, int) and episode > 0:
					lines.append(f'\t\t<episode-num system="xmltv_ns">{season - 1}.{episode - 1}.</episode-num>\n')
			et = str(e.get("et") or "").upper()
			quality = "UHDTV" if et == "UHD" else ("HDTV" if (et == "HD" or e.get("hd")) else "")
			if e.get("w") or quality:
				lines.append('\t\t<video>\n')
				if e.get("w"):
					lines.append('\t\t\t<aspect>16:9</aspect>\n')
				if quality:
					lines.append(f'\t\t\t<quality>{quality}</quality>\n')
				lines.append('\t\t</video>\n')
			stereo = AUDIO_STEREO_MAP.get(str(e.get("at") or "").upper())
			if stereo:
				lines.append(f'\t\t<audio>\n\t\t\t<stereo>{stereo}</stereo>\n\t\t</audio>\n')
			if e.get("new"):
				lines.append('\t\t<new />\n')
			if e.get("s") or e.get("cc"):
				lines.append('\t\t<subtitles type="teletext" />\n')
			if e.get("signed"):
				lines.append('\t\t<subtitles type="deaf-signed" />\n')
			rating = e.get("r")
			if rating:
				lines.append(f'\t\t<rating>\n\t\t\t<value>{escape(str(rating))}</value>\n\t\t</rating>\n')
			lines.append('\t</programme>\n')
		print(f"  {sid_str} ({name}): {len(events)} Sendungen", file=sys.stderr)
	lines.append('</tv>\n')
	print(f"Gesamt: {total} Sendungen, {len(ids)} Sender", file=sys.stderr)
	return "".join(lines)


def main():
	parser = argparse.ArgumentParser()
	parser.add_argument("--list", action="store_true", help="Alle Sender (sid, Nr, Format, Genre, Name) anzeigen und beenden")
	parser.add_argument("--ids", help="Kommagetrennte Sender-IDs (überschreibt IDS)")
	parser.add_argument("--days", type=int, default=DAYS)
	parser.add_argument("--output", default=OUTPUT)
	parser.add_argument("--territory", default=TERRITORY, help="Region (DE oder AT)")
	parser.add_argument("--image-type", default=IMAGE_TYPE, choices=["cover", "16-9", "background"])
	parser.add_argument("--image-width", type=int, default=IMAGE_WIDTH, help="Bildbreite in px (0 = unskaliertes Original)")
	parser.add_argument("--enrich", action="store_true", default=ENRICH_ENTITY_SEARCH, help="Details über entity.de.search.sky.com ergänzen")
	args = parser.parse_args()

	if args.list:
		session = requests.Session()
		services = fetch_services(session, build_headers(args.territory))
		for sid, info in sorted(services.items(), key=lambda kv: int(kv[1]["num"]) if str(kv[1]["num"]).isdigit() else 9999):
			genre = SERVICE_GENRES.get(info.get("service_genre"), "-")
			fmt = info.get("format") or "-"
			print(f'{sid:>6}  Nr {str(info["num"]):>4}  {fmt:<4}  {genre:<13}  {info["name"]}')
		return

	ids = [s.strip() for s in args.ids.split(",") if s.strip()] if args.ids else IDS
	xml = build(
		ids,
		args.days,
		territory=args.territory,
		image_type=args.image_type,
		image_width=args.image_width,
		enrich=args.enrich,
	)
	# Vor dem Schreiben auf Gültigkeit prüfen
	import xml.etree.ElementTree as ET
	ET.fromstring(xml)
	with open(args.output, "w", encoding="utf-8") as fh:
		fh.write(xml)
	with open(args.output, "rb") as src, gzip.open(args.output + ".gz", "wb") as dst:
		dst.writelines(src)
	print(f"Geschrieben: {args.output} (+ .gz)", file=sys.stderr)


if __name__ == "__main__":
	main()
