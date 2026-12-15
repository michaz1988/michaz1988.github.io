# -*- coding: utf-8 -*-
"""Sky Germany EPG adapter for the public Sky schedule, detail and image APIs."""
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests
import xbmc

from resources.lib.grabber import ADDON, Programme, Provider, request_json, text, utc_time

NAME = "SKY (DE)"
BASE = "https://atlantis.epgsky.com"
IMAGE_BASE = "https://de.imageservice.sky.com/pd-image"
LOGO_BASE = "https://de.imageservice.sky.com/logo"
DETAIL_BASE = "https://entity.de.search.sky.com/entity/search/v1/skygo/home/4/0/skyq/programme"
HEADERS = {"x-skyott-provider": "SKY", "x-skyott-proposition": "SKYQ", "x-skyott-territory": "DE",
	"x-skyott-device": "MOBILE", "x-skyott-platform": "ANDROID", "x-skyott-language": "de",
	"User-Agent": "okhttp/4.12.0"}

# Varianten ohne eigenes Sky-Logo nutzen das Logo des Hauptsenders: sid -> (sid, Name)
LOGO_ALIASES = {"9138": ("38", "HGTV"), "1118": ("1108", "WELT HD"), "7510": ("1424", "RTL"),
	"5002": ("2601", "K-TV"), "1107": ("3106", "Shop LC"), "6915": ("6915", "TV5MONDE EUROPE")}

# Hauptgenre "eg"; eg == 1 wird ueber "esg" in Serie/Spielfilm getrennt.
EVENT_GENRES = {0: "Kinder", 2: "Dokumentation", 3: "Show & Unterhaltung", 4: "Sport",
	5: "Kinder", 6: "Musik", 7: "Musik", 8: "Dokumentation", 9: "Dokumentation", 10: "Kinder"}
SERIES_SUBGENRES = {5, 8}
STEREO = {"DD": "dolby digital", "DS": "surround", "S": "stereo"}

RE_EPISODE_PREFIX = re.compile(r"^(.+?)\s+-\s+\d+\.\s*Staffel,\s*Folge\s*\d+:\s*(.+)$", re.S)
RE_GENERIC_TITLE = re.compile(r"^(Folge|Episode)\s*\d+$", re.I)
RE_TRAILING_META = re.compile(
	r"(?:\d+\s*Min\.\s+)?"
	r"(?P<country>[A-Z]{1,4}(?:/[A-Z]{1,4}){0,5})\s+(?P<year>(?:19|20)\d{2})\.\s*"
	r"(?:\d+\s*Min\.\s+)?"
	r"(?:Von\s+(?P<dir>[^.]+?)(?:,\s*mit\s+(?P<cast>[^.]+?))?\.\s*)?"
	r"(?:Ab\s+\d+\s+Jahren\.?\s*)?$")

_details = {}  # programmeuuid -> Details ({} = unbekannt), gilt fuer alle Sender
_detail_state = {"ok": 0, "failed": 0}


def logo_url(item):
	"""Offizielles Sky-Logo, aus sid und Name berechnet (auch fuer alte Senderauswahlen)."""
	sid = text(item.get("contentId"))
	sid, name = LOGO_ALIASES.get(sid, (sid, text(item.get("name"))))
	slug = re.sub(r"[^a-z0-9]", "", (sid + name).lower())
	return "%s/skychb_%s/LOGO_NON_PADDED" % (LOGO_BASE, slug)


def channels():
	output, seen = [], set()
	for bouquet in ("4", "8"):
		try:
			data = request_json(requests, "get", "%s/as/services/%s/0" % (BASE, bouquet), headers=HEADERS)
		except RuntimeError:
			if bouquet == "4":
				raise
			continue
		for row in data.get("services", []):
			sid = text(row.get("sid"))
			if not sid or sid in seen:
				continue
			seen.add(sid)
			item = {"contentId": sid, "name": text(row.get("t") or sid), "channelNumber": text(row.get("c"))}
			item["pictures"] = [{"href": logo_url(item)}]
			output.append(item)
	return output


def fetch_detail(uuid):
	# Dienst nicht erreichbar: nach 40 Fehlern ohne einen Erfolg nicht weiter versuchen
	if not _detail_state["ok"] and _detail_state["failed"] >= 40:
		return
	try:
		data = request_json(requests, "get", "%s/%s?src=svod&src=cup&src=ott&src=linear&order=start&page=1" %
			(DETAIL_BASE, uuid), attempts=2, timeout=15, headers=HEADERS)
		found = data.get("programmes") or []
		_details[uuid] = found[0] if found else {}
		_detail_state["ok"] += 1
	except RuntimeError:
		_detail_state["failed"] += 1


def load_details(events):
	if ADDON.getSetting("enable_skyDE_details").lower() == "false":
		return
	uuids = {row["programmeuuid"] for row in events if row.get("programmeuuid")}
	missing = [uuid for uuid in uuids if uuid not in _details]
	if missing:
		with ThreadPoolExecutor(max_workers=4) as pool:
			list(pool.map(fetch_detail, missing))


def names(value):
	return [name.strip() for name in text(value).split(",") if name.strip()]


def parse(row, duration):
	title, synopsis = text(row.get("t")), text(row.get("sy"))
	season, episode = text(row.get("seasonnumber")), text(row.get("episodenumber"))
	subtitle = country = year = ""
	directors, actors = [], []
	if season or episode or row.get("seriesuuid"):
		match = RE_EPISODE_PREFIX.match(synopsis)
		if match and match.group(1).strip().lower() != title.lower():
			subtitle = match.group(1).strip()
	match = RE_TRAILING_META.search(synopsis)
	if match:
		country, year = match.group("country"), match.group("year")
		directors, actors = names(match.group("dir")), names(match.group("cast"))

	detail = _details.get(row.get("programmeuuid")) or {}
	episode_title = text(detail.get("t"))
	if (RE_GENERIC_TITLE.match(subtitle) or not subtitle) and detail.get("seriestitle"):
		if episode_title and episode_title.lower() != title.lower():
			subtitle = episode_title
	if RE_GENERIC_TITLE.match(subtitle):
		subtitle = ""
	full = text(detail.get("sy"))
	if synopsis.endswith("...") and len(full) > len(synopsis.split(" - ", 1)[-1]):
		synopsis = full
	series = text(detail.get("seriessynopsis"))
	if series and series not in synopsis:
		synopsis = ("%s\n\nÜber die Serie: %s" % (synopsis, series)).strip()

	try:
		main_genre = int(row.get("eg"))
	except (TypeError, ValueError):
		main_genre = None
	if main_genre == 1:
		genre = "Serie" if row.get("esg") in SERIES_SUBGENRES else "Spielfilm"
	else:
		genre = EVENT_GENRES.get(main_genre)

	event_type = text(row.get("et")).upper()
	subtitle_types = (["teletext"] if row.get("s") or row.get("cc") else []) + (["deaf-signed"] if row.get("signed") else [])
	uuid = row.get("programmeuuid")
	return Programme(channel="", title=title, start=utc_time(row["st"]), stop=utc_time(int(row["st"]) + duration),
		desc=synopsis, subtitle=subtitle, country=country, date=year, directors=directors, actors=actors,
		picture="%s/%s/cover" % (IMAGE_BASE, uuid) if uuid else "", genres=[genre] if genre else [],
		season=season, episode=episode, age_rating=text(row.get("r")),
		orig_language=text(detail.get("mainOriginalLanguage")).split("-")[0],
		aspect="16:9" if row.get("w") else "",
		quality="UHDTV" if event_type == "UHD" else ("HDTV" if event_type == "HD" or row.get("hd") else ""),
		stereo=STEREO.get(text(row.get("at")).upper(), ""), new=bool(row.get("new")), subtitle_types=subtitle_types)


def programmes(item, days):
	today = datetime.now(timezone.utc)
	events = {}
	for offset in range(-1, days):  # ab gestern, damit die laufende Nachtsendung nicht fehlt
		day = (today + timedelta(days=offset)).strftime("%Y%m%d")
		try:
			data = request_json(requests, "get", "%s/as/schedule/%s/%s" % (BASE, day, item["contentId"]), headers=HEADERS)
		except RuntimeError as exc:
			xbmc.log("[%s] %s" % (NAME, exc), xbmc.LOGWARNING)
			continue
		for block in data.get("schedule", []):
			for row in block.get("events", []):
				if text(row.get("st")).isdigit():
					events.setdefault(int(row["st"]), row)

	load_details(list(events.values()))
	starts = sorted(events)
	output = []
	for start, following in zip(starts, starts[1:] + [None]):
		row = events[start]
		try:
			duration = int(row.get("d") or 0)
			if duration <= 0:
				duration = following - start if following else 60
			output.append(parse(row, duration))
		except (KeyError, TypeError, ValueError, OverflowError, OSError):
			continue
	return output


_runtime = Provider("skyDE", NAME, channels, programmes, map_channel=lambda item: text(item.get("contentId")),
	channel_icon=logo_url)
get_channellist = lambda: {"channellist": channels()}
select_channels = _runtime.select
startup = _runtime.startup
create_xml_channels = _runtime.create_channels
create_xml_broadcast = _runtime.create_programmes

if len(sys.argv) > 1 and sys.argv[1] == "select_channels_skyDE":
	select_channels()
