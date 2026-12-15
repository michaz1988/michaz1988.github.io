#!/usr/bin/env python3
"""Create the XMLTV guide published by the daily GitHub workflow."""

import argparse
import gzip
import os
import re
import shutil
import time
import uuid
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

import requests

import sky_guide


# Hauptquelle ist Sky (sky_guide.py): tvg-id aus tv.m3u -> Sky-sid.
# Die XMLTV-ID bleibt die tvg-id. Sky-sids sind ein eigener Nummernkreis!
SKY_CHANNELS = {
	"471": "127", "56": "1150", "537": "1100", "71": "826", "104": "377", "58": "604",
	"115": "3228", "761": "3223", "468": "2027", "778": "2028", "51": "631", "531": "404",
	"148": "28", "532": "8652", "4004": "402", "511": "5503", "12188": "132", "12189": "122",
	"507": "5402", "389": "2502", "154": "22", "452": "113", "49": "650", "218": "401",
	"485": "8667", "44": "1302", "12043": "1306", "57": "1160", "48": "651", "627": "168",
	"70": "829", "66": "1204", "12045": "48", "453": "130", "626": "2026", "47": "635",
	"551": "8680", "146": "605", "54": "4911", "55": "4912", "757": "3308", "759": "3309",
	"194": "609", "40": "1301", "783": "1304", "402": "5303", "PULS24": "5304", "52": "654",
	"771": "3019", "552": "518", "38": "1200", "41": "1205", "763": "1951", "12033": "1206",
	"39": "1300", "338": "2500", "770": "4913", "694": "1303", "767": "110", "613": "116",
	"614": "107", "610": "131", "603": "13", "12148": "112", "615": "23", "12147": "118",
	"12046": "147", "12184": "142", "64": "5505", "564": "4300", "43": "1931", "50": "637",
	"100": "734", "277": "5401", "4003": "100", "601": "2030", "782": "101", "42": "1201",
	"12125": "1207", "12035": "136", "633": "140", "590": "123", "46": "8332", "175": "1108",
	"37": "1110", "276": "1170", "659": "1130",
}
# Ersatzquellen fuer Sender ohne Sky-Programm: alles Uebrige kommt von TV Digital,
# ausser diesen tvg-ids, die nur Magenta liefert (tvg-id -> Magenta contentId).
MAGENTA_CHANNELS = {"18": "18", "4005": "60"}
# Bricht ab, wenn mehr als dieser Anteil der Sky-Sender leer bleibt (kein kaputtes Release).
MAX_EMPTY_SKY_SHARE = 0.15
PLAYLIST = Path(__file__).resolve().parent.parent / "tv.m3u"
# Magenta-contentIds, deren XMLTV-ID abweicht (60 ist bei TV Digital ein anderer Sender).
MAGENTA_XMLTV_IDS = {v: k for k, v in MAGENTA_CHANNELS.items() if v != k}
ADDON_VERSION = "2.1"
LANG = "de"
ENABLE_RATING_MAPPER = True
EPISODE_FORMAT = "onscreen"  # "onscreen" or "xmltv_ns"
MAX_WORKERS = 8

NO_INFO_TEXT = "No Program Information available"

mac = str(uuid.uuid4())
ter = str(uuid.uuid4())

TVD_HEADERS = {'user-agent': 'PIT-TVdigital-Android/14', 'accept-encoding': 'gzip'}
TVD_CHANNELS_URL = 'https://mobile.tvdigital.de/appdata?appVersion=50&bundleId=de.funke.tvdigital'
TVD_URL_SUFFIX = "&tmpl=app&device=androidv14&displayDensity=200&sdkInt=35"
TVD_PROGRAM_URL = "https://mobile.tvdigital.de/programbystation?data="
TVD_DETAIL_URL = "https://mobile.tvdigital.de/broadcastdetails?data="
TVD_ICON_URL = "https://sender.epglogos.de/240x200/"

MAGENTA_AUTH_URL = 'https://api.prod.sngtv.magentatv.de/EPG/JSON/Authenticate'
MAGENTA_CHANNELS_URL = 'https://api.prod.sngtv.magentatv.de/EPG/JSON/AllChannel'
MAGENTA_DATA_URL = 'https://api.prod.sngtv.magentatv.de/EPG/JSON/PlayBillList?userContentFilter=241221015&sessionArea=1&SID=ottall&T=PC_firefox_75'
MAGENTA_AUTH_PAYLOAD = '{"areaid":"1","cnonce":"c4b11948545fb3089720dd8b12c81f8e","mac":"'+mac+'","preSharedKeyID":"NGTV000001","subnetId":"4901","templatename":"NGTV","terminalid":"'+ter+'","terminaltype":"WEB-MTV","terminalvendor":"WebTV","timezone":"UTC","usergroup":"-1","userType":3,"utcEnable":1}'
MAGENTA_CHANNELS_PAYLOAD = {'properties': [{'name': 'logicalChannel','include': '/channellist/logicalChannel/contentId,/channellist/logicalChannel/name,/channellist/logicalChannel/pictures/picture/imageType,/channellist/logicalChannel/pictures/picture/href'}],'metaDataVer': 'Channel/1.1', 'channelNamespace': '2','filterlist': [{'key': 'IsHide', 'value': '-1'}], 'returnSatChannel': '0'}
MAGENTA_HEADERS = {'Host': 'api.prod.sngtv.magentatv.de',
					'origin': 'https://web.magentatv.de',
					'referer': 'https://web.magentatv.de/',
					'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36',
					'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
					'Accept-Language': 'de,en-US;q=0.7,en;q=0.3',
					'Accept-Encoding': 'gzip, deflate, br',
					'Connection': 'keep-alive',
					'Upgrade-Insecure-Requests': '1'}
MAGENTA_AUTH_ATTEMPTS = 120
MAGENTA_NETWORK_RETRIES = 5


@dataclass
class Channel:
	id: str
	name: str
	icon: str = ""


@dataclass
class Programme:
	channel: str
	title: str
	start: str  # YYYYmmddHHMMSS, UTC
	stop: str
	desc: str = ""
	country: str = ""
	picture: str = ""
	subtitle: str = ""
	genres: list = field(default_factory=list)
	date: str = ""
	season: str = ""
	episode: str = ""
	age_rating: str = ""
	star_rating: str = ""
	directors: list = field(default_factory=list)
	producers: list = field(default_factory=list)
	actors: list = field(default_factory=list)
	rating_mapper: bool = False
	live: bool = False
	rerun: bool = False
	scores: str = ""  # TV-Digital-Wertung, z. B. "Action 3/5"


# ---------------------------------------------------------------- helpers

def text(value):
	"""Convert a JSON value (str, int, None ...) to a stripped string."""
	return "" if value is None else str(value).strip()


def split_names(value):
	"""Split a comma separated string into a list of non-empty names."""
	return [part.strip() for part in text(value).split(',') if part.strip()]


def esc(value):
	"""Escape text and attribute values (including double quotes)."""
	return escape(text(value), {'"': "&quot;"})


def format_time(moment):
	return moment.astimezone(timezone.utc).strftime('%Y%m%d%H%M%S')


def parse_iso(value):
	moment = datetime.fromisoformat(text(value).replace('Z', '+00:00'))
	if moment.tzinfo is None:
		moment = moment.replace(tzinfo=timezone.utc)
	return format_time(moment)


def parse_magenta_time(value):
	moment = datetime.strptime(text(value).split(' UTC')[0], '%Y-%m-%d %H:%M:%S')
	return format_time(moment.replace(tzinfo=timezone.utc))


def first_number(value):
	match = re.search(r"\d+", text(value))
	return match.group(0) if match else ""


def request_json(client, method, url, attempts=5, timeout=30, **kwargs):
	"""Request JSON with exponential backoff and a useful final error.

	Network errors, HTTP 429 and 5xx are retried (2s, 4s, 8s, 16s ...).
	Other 4xx answers will not change on a retry and fail immediately.
	"""
	error = None
	for attempt in range(attempts):
		try:
			response = getattr(client, method)(url, timeout=timeout, **kwargs)
			response.raise_for_status()
			return response.json()
		except (requests.RequestException, ValueError) as exc:
			error = exc
			status = getattr(getattr(exc, "response", None), "status_code", None)
			if status is not None and 400 <= status < 500 and status != 429:
				break
			if attempt + 1 < attempts:
				time.sleep(min(60, 2 ** (attempt + 1)))
	raise RuntimeError("JSON request failed for %s: %s" % (url, error))


def get_epg_length(days_to_grab, form="%Y-%m-%dT%H:%M:00.000Z"):
	"""Return (start, end) of the grab window as UTC strings."""
	calc_today = datetime.now(timezone.utc) - timedelta(days=1)
	calc_then = calc_today + timedelta(days=days_to_grab + 1)
	return calc_today.strftime(form), calc_then.strftime(form)


def magenta_session():
	"""Authenticate against Magenta and return a session carrying the CSRF header."""
	network_errors = 0
	for _ in range(MAGENTA_AUTH_ATTEMPTS):
		session = requests.Session()
		try:
			response = session.post(MAGENTA_AUTH_URL, timeout=10, data=MAGENTA_AUTH_PAYLOAD, headers=MAGENTA_HEADERS)
			response.raise_for_status()
			retcode = text(response.json().get("retcode", "0"))
		except (requests.RequestException, ValueError) as exc:
			network_errors += 1
			if network_errors >= MAGENTA_NETWORK_RETRIES:
				raise RuntimeError("Magenta authentication failed: %s" % exc)
			time.sleep(min(10, 2 ** network_errors))
			continue
		if retcode == "-2":
			time.sleep(0.1)
			continue
		break
	else:
		raise RuntimeError("Magenta authentication did not return a session")
	if "CSRFSESSION" not in session.cookies:
		raise RuntimeError("Magenta authentication returned no CSRF cookie")
	session.headers.update({'X_CSRFToken': session.cookies["CSRFSESSION"]})
	return session


# ---------------------------------------------------------------- rendering

def clean_description(value):
	value = text(value).replace('  ', ' ').replace('<br/>', '\n').replace('<br />', '\n')
	return value.replace('\n\n', '\n')


def description_text(prog):
	"""Description, optionally prefixed with the rating mapper header line."""
	description = clean_description(prog.desc)
	marks = " • ".join(label for label, active in (("LIVE", prog.live), ("Wiederholung", prog.rerun)) if active)
	scores = f"Wertung: {prog.scores}" if prog.scores else ""
	description = "\n".join(part for part in (marks, description, scores) if part)
	if not description or not prog.rating_mapper:
		return description
	parts = [
		f'({prog.country})' if prog.country else '',
		prog.date,
		f'• S{prog.season}' if prog.season else '',
		f'E{prog.episode}' if prog.episode else '',
		f'• FSK {prog.age_rating}' if prog.age_rating else '',
	]
	header = ' '.join(' '.join(parts).split())
	return f'{header}\n{description}' if header else description


def episode_lines(prog):
	season, episode = prog.season, prog.episode
	if not season and not episode:
		return []
	if EPISODE_FORMAT == 'xmltv_ns':
		season_ns = int(season) - 1 if season else 0
		episode_ns = int(episode) - 1 if episode else 0
		return [f'\t\t<episode-num system="xmltv_ns">{season_ns} . {episode_ns} . </episode-num>\n']
	if EPISODE_FORMAT == 'onscreen':
		label = ' '.join(part for part in (f'S{season}' if season else '', f'E{episode}' if episode else '') if part)
		return [f'\t\t<episode-num system="onscreen">{esc(label)}</episode-num>\n']
	return []


def render_programme(prog):
	"""Render one <programme> element (empty string if essential data is missing)."""
	if not (prog.start and prog.stop and prog.title):
		return ''
	out = [f'\n\t<programme start="{esc(prog.start)} +0000" stop="{esc(prog.stop)} +0000" channel="{esc(prog.channel)}">\n',
		f'\t\t<title lang="{LANG}">{esc(prog.title)}</title>\n']
	if prog.subtitle:
		out.append(f'\t\t<sub-title lang="{LANG}">{esc(prog.subtitle)}</sub-title>\n')
	description = description_text(prog)
	if description:
		out.append(f'\t\t<desc lang="{LANG}">{esc(description)}</desc>\n')
	credits = (('director', prog.directors), ('actor', prog.actors), ('producer', prog.producers))
	if any(names for _, names in credits):
		out.append('\t\t<credits>\n')
		for tag, names in credits:
			out.extend(f'\t\t\t<{tag}>{esc(name)}</{tag}>\n' for name in names)
		out.append('\t\t</credits>\n')
	if prog.date:
		out.append(f'\t\t<date>{esc(prog.date)}</date>\n')
	genres = prog.genres + (["Live"] if prog.live else [])
	out.extend(f'\t\t<category lang="{LANG}">{esc(genre)}</category>\n' for genre in genres)
	if prog.picture:
		out.append(f'\t\t<icon src="{esc(prog.picture)}"/>\n')
	if prog.country:
		out.append(f'\t\t<country>{esc(prog.country)}</country>\n')
	out.extend(episode_lines(prog))
	if prog.age_rating:
		out.append(f'\t\t<rating>\n\t\t\t<value>{esc(prog.age_rating)}</value>\n\t\t</rating>\n')
	if prog.star_rating:
		out.append(f'\t\t<star-rating system="IMDb">\n\t\t\t<value>{int(prog.star_rating) / 10}/10</value>\n\t\t</star-rating>\n')
	out.append('\t</programme>\n')
	return ''.join(out)


def render_channels(channels):
	out = []
	for channel in channels:
		out.append(f'\t<channel id="{esc(channel.id)}">\n')
		out.append(f'\t\t<display-name lang="{LANG}">{esc(channel.name)}</display-name>\n')
		out.append(f'\t\t<icon src="{esc(channel.icon)}" />\n')
		out.append('\t</channel>\n')
	return ''.join(out)


# ---------------------------------------------------------------- TV Digital

def tvdigital_channels(channel_ids):
	response = request_json(requests, "get", TVD_CHANNELS_URL, headers=TVD_HEADERS)["channels"]
	return [
		Channel(str(c['id']), text(c['name']), TVD_ICON_URL + text(c['img']))
		for c in response if int(c['id']) in channel_ids
	]


def tvdigital_overview_details(session, day_timestamp, channel_ids):
	"""Fetch the broadcast details of all channels for one day."""
	params = '{"date":%s,"channels":%s}' % (day_timestamp, channel_ids)
	overview = request_json(session, "get", TVD_PROGRAM_URL + quote(params) + TVD_URL_SUFFIX)
	batches = [[b["id"] for b in station["broadcasts"]] for station in overview]
	return [ids for ids in batches if ids]


def tvdigital_details(session, broadcast_ids):
	params = '{"broadcasts":%s}' % broadcast_ids
	return request_json(session, "get", TVD_DETAIL_URL + quote(params) + TVD_URL_SUFFIX)


def tvdigital_scores(values):
	"""["Humor", 0, "Action", 3, ...] -> "Action 3/5" (Nullwerte weglassen)."""
	values = values or []
	return ", ".join(f"{name} {score}/5" for name, score in zip(values[::2], values[1::2]) if score)


def tvdigital_programme(item):
	director_names, actor_names = [], []
	people = item.get('G') or []
	for name, role in zip(people[::2], people[1::2]):
		if role == "Regie":
			director_names.append(text(name))
		else:
			actor_names.append(f"{text(name)} als {text(role)}")
	description = ""
	if item.get('o'):
		description = text(item['o']) + "\n"
	if item.get('H'):
		description += '\n'.join(text(line) for line in item['H'])
	return Programme(
		channel=text(item['n']),
		title=text(item.get('title')),
		start=format_time(datetime.fromtimestamp(item['startTime'], timezone.utc)),
		stop=format_time(datetime.fromtimestamp(item['z'], timezone.utc)) if item.get('z') else "",
		desc=description or NO_INFO_TEXT,
		country=text(item.get('u')),
		picture=text(item.get('w')).replace('/800x500/', '/1920x1200/'),
		subtitle=text(item.get('E')),
		genres=split_names(item.get('t')),
		date=text(item.get('v')),
		season=first_number(item.get('B')),
		episode=first_number(item.get('C')),
		age_rating=text(item.get('K')),
		directors=director_names, actors=actor_names,
		scores=tvdigital_scores(item.get('F')),
		rating_mapper=ENABLE_RATING_MAPPER,
	)


def tvdigital_programmes(days_to_grab, channel_ids):
	"""Fetch all programmes in parallel; ordered by channel list, then start time."""
	day_start = datetime.now(timezone.utc) - timedelta(days=1)
	day_timestamps = [int((day_start + timedelta(days=i)).timestamp()) for i in range(days_to_grab + 1)]
	session = requests.Session()
	with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
		batches = []
		for ids_per_day in pool.map(lambda day: tvdigital_overview_details(session, day, channel_ids), day_timestamps):
			batches.extend(ids_per_day)
		items = []
		for details in pool.map(lambda ids: tvdigital_details(session, ids), batches):
			items.extend(details)

	by_channel = {}
	for item in items:
		try:
			prog = tvdigital_programme(item)
		except (KeyError, IndexError, TypeError, ValueError, AttributeError, OverflowError, OSError):
			continue
		# the same broadcast is returned again at the day boundary: dedupe by start time
		by_channel.setdefault(prog.channel, {}).setdefault(prog.start, prog)
	programmes = []
	for channel_id in channel_ids:
		channel_progs = by_channel.get(str(channel_id), {})
		ordered = [channel_progs[start] for start in sorted(channel_progs)]
		# TV Digital liefert teils kein Ende (z=0 -> 1970): Ende = Start der naechsten Sendung
		for prog, following in zip(ordered, ordered[1:] + [None]):
			if prog.stop and prog.stop > prog.start:
				continue
			if following is None:
				continue  # letzte Sendung ohne Ende: weglassen
			prog.stop = following.start
		programmes.extend(p for p in ordered if p.stop and p.stop > p.start)
	return programmes


# ---------------------------------------------------------------- Magenta

def magenta_channels(session, content_ids):
	response = request_json(
		session, "post", MAGENTA_CHANNELS_URL,
		json=MAGENTA_CHANNELS_PAYLOAD, headers=MAGENTA_HEADERS,
	)
	channels = []
	for channel in response["channellist"]:
		channel_id = text(channel['contentId'])
		if channel_id not in content_ids:
			continue
		icon = ""
		for image in channel.get('pictures') or []:
			if image.get('imageType') == '15':
				icon = text(image.get('href'))
		channels.append(Channel(MAGENTA_XMLTV_IDS.get(channel_id, channel_id), text(channel['name']), icon))
	return channels


def magenta_programme(channel_id, item):
	try:
		picture = item['pictures'][1]['href']
	except (KeyError, IndexError, TypeError):
		picture = ''
	cast = item.get('cast') or {}
	age_rating = text(item.get('ratingid'))
	return Programme(
		channel=MAGENTA_XMLTV_IDS.get(channel_id, channel_id),
		title=text(item.get('name')),
		start=parse_magenta_time(item['starttime']),
		stop=parse_magenta_time(item['endtime']),
		desc=text(item.get('introduce')),
		country=text(item.get('country')).upper(),
		picture=text(picture),
		subtitle=text(item.get('subName')),
		genres=split_names(item.get('genres')),
		date=text(item.get('producedate')).split('-')[0],
		season=text(item.get('seasonNum')),
		episode=text(item.get('subNum')),
		age_rating='' if age_rating == '-1' else age_rating,
		directors=split_names(cast.get('director')),
		producers=split_names(cast.get('producer')),
		actors=[text(c["castName"]) for c in item.get('casts') or []],
		live=text(item.get('isLive')) == "1",
		rerun=text(item.get('rerun')) == "1",
		rating_mapper=ENABLE_RATING_MAPPER,
	)


def magenta_programmes(session, days_to_grab, content_ids):
	starttime, endtime = get_epg_length(days_to_grab, form="%Y%m%d%H%M%S")
	programmes = []
	for channel_id in content_ids:
		payload = {'channelid': channel_id, 'type': '2', 'offset': '0', 'count': '-1', 'isFillProgram': '1','properties': '[{"name":"playbill","include":"ratingForeignsn,isLive,rerun,id,channelid,name,subName,starttime,endtime,cast,casts,country,producedate,ratingid,pictures,type,introduce,foreignsn,seriesID,genres,subNum,seasonNum"}]','endtime': endtime, 'begintime': starttime}
		items = request_json(
			session, "post", MAGENTA_DATA_URL, json=payload, headers=MAGENTA_HEADERS,
		)['playbilllist']
		for item in items:
			try:
				programmes.append(magenta_programme(channel_id, item))
			except (KeyError, IndexError, TypeError, ValueError, AttributeError):
				continue
	return programmes


# ---------------------------------------------------------------- output

def playlist_channels(path=PLAYLIST):
	"""{tvg-id: Sendername} in Playlist-Reihenfolge."""
	channels = {}
	for line in path.read_text(encoding="utf-8").splitlines():
		match = re.match(r'#EXTINF.*?tvg-id="([^"]+)".*,(.*)$', line)
		if match:
			channels.setdefault(match.group(1), match.group(2).strip())
	if not channels:
		raise RuntimeError("Keine Sender mit tvg-id in %s" % path)
	return channels


def build_sky(days_to_grab, sky, names):
	"""XMLTV von Sky (inkl. Vortag), aufgeteilt in (Senderteil, Programmteil)."""
	xml = sky_guide.build(
		list(sky.values()), days_to_grab, past_days=1,
		xmltv_ids={sid: tvg_id for tvg_id, sid in sky.items()},
		names={sid: names[tvg_id] for tvg_id, sid in sky.items()},
	)
	root = ET.fromstring(xml)
	filled = {prog.get("channel") for prog in root.iter("programme")}
	empty = [names[tvg_id] for tvg_id in sky if tvg_id not in filled]
	if len(empty) > len(sky) * MAX_EMPTY_SKY_SHARE:
		raise RuntimeError("Sky lieferte fuer %d von %d Sendern nichts: %s" % (len(empty), len(sky), empty[:10]))
	if empty:
		print("Sky ohne Programm: %s" % ", ".join(empty))
	channels, programmes = [], []
	for element in root:
		element.tail = None
		block = "\t" + ET.tostring(element, encoding="unicode") + "\n"
		(channels if element.tag == "channel" else programmes).append(block)
	return "".join(channels), "".join(programmes)


def build_guide(days_to_grab):
	names = playlist_channels()
	sky = {tvg_id: SKY_CHANNELS[tvg_id] for tvg_id in names if tvg_id in SKY_CHANNELS}
	rest = [tvg_id for tvg_id in names if tvg_id not in sky]
	magenta_ids = [MAGENTA_CHANNELS[tvg_id] for tvg_id in rest if tvg_id in MAGENTA_CHANNELS]
	tvd_ids = [int(tvg_id) for tvg_id in rest if tvg_id not in MAGENTA_CHANNELS and tvg_id.isdigit()]
	print(f"tv.m3u: {len(names)} Sender, davon {len(sky)} Sky, {len(tvd_ids)} TV Digital, {len(magenta_ids)} Magenta")

	sky_channel_xml, sky_programme_xml = build_sky(days_to_grab, sky, names)
	session = magenta_session()
	tvd_channels = tvdigital_channels(tvd_ids)
	mag_channels = magenta_channels(session, magenta_ids)
	covered = set(sky) | {c.id for c in tvd_channels + mag_channels}
	missing = [f"{names[i]} ({i})" for i in names if i not in covered]
	if missing:
		print("Ohne EPG-Quelle: %s" % ", ".join(missing))

	out = ['<?xml version="1.0" encoding="UTF-8" ?>\n<!DOCTYPE tv SYSTEM "xmltv.dtd">\n<!-- created on {} -->\n<tv generator-info-name="make_guide.py {}">\n'.format(datetime.now(timezone.utc), ADDON_VERSION)]
	out.append(sky_channel_xml)
	out.append(render_channels(tvd_channels))
	out.append(render_channels(mag_channels))
	out.append(sky_programme_xml)

	for label, fetch in (
		("TV Digital", lambda: tvdigital_programmes(days_to_grab, tvd_ids)),
		("Magenta", lambda: magenta_programmes(session, days_to_grab, magenta_ids)),
	):
		programmes = fetch()
		out.extend(render_programme(prog) for prog in programmes)
		print(f"{label} PROGRAMME LIST ready ({len(programmes)} programmes)")

	out.append('\n</tv>\n')
	return "".join(out)


def write_guide(output_dir, xml_content):
	ET.fromstring(xml_content)
	guide_path = output_dir / "guide.xml"
	gzip_path = output_dir / "guide.xml.gz"
	guide_tmp = guide_path.with_suffix(".xml.tmp")
	gzip_tmp = gzip_path.with_suffix(".gz.tmp")
	try:
		guide_tmp.write_text(xml_content, encoding="utf-8")
		with guide_tmp.open("rb") as source:
			with gzip.open(gzip_tmp, "wb") as destination:
				shutil.copyfileobj(source, destination)
		os.replace(guide_tmp, guide_path)
		os.replace(gzip_tmp, gzip_path)
	finally:
		for temporary in (guide_tmp, gzip_tmp):
			if temporary.exists():
				temporary.unlink()


def parse_args():
	parser = argparse.ArgumentParser()
	parser.add_argument(
		"--output-dir",
		type=Path,
		default=Path(__file__).resolve().parent.parent,
	)
	parser.add_argument("--days", type=int, default=3)
	return parser.parse_args()


def main():
	args = parse_args()
	if args.days < 1:
		raise ValueError("--days must be at least 1")
	output_dir = args.output_dir.resolve()
	output_dir.mkdir(parents=True, exist_ok=True)
	write_guide(output_dir, build_guide(args.days))
	print("EPG ready")


if __name__ == "__main__":
	main()
