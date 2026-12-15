# -*- coding: utf-8 -*-
"""Shared Kodi channel selection, request handling and XMLTV rendering."""

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from xml.sax.saxutils import escape, quoteattr

import requests
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from resources.lib import channel_selector, xml_structure

ADDON = xbmcaddon.Addon(id="service.takealug.epg-grabber")
ADDON_NAME = ADDON.getAddonInfo("name")
ADDON_VERSION = ADDON.getAddonInfo("version")
DATA_PATH = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
NO_INFO = "No Program Information available"
MAX_WORKERS = 8


@dataclass
class Programme:
	channel: str
	title: str
	start: str
	stop: str
	desc: str = ""
	country: str = ""
	picture: str = ""
	subtitle: str = ""
	genres: list = field(default_factory=list)
	other_categories: list = field(default_factory=list)
	date: str = ""
	season: str = ""
	episode: str = ""
	age_rating: str = ""
	star_rating: str = ""
	directors: list = field(default_factory=list)
	producers: list = field(default_factory=list)
	actors: list = field(default_factory=list)
	rating_mapper: bool = False
	orig_language: str = ""
	aspect: str = ""
	quality: str = ""
	stereo: str = ""
	new: bool = False
	subtitle_types: list = field(default_factory=list)  # "teletext", "deaf-signed"


def text(value):
	return "" if value is None else str(value).strip()


def split_names(value):
	if isinstance(value, (list, tuple)):
		return [text(part) for part in value if text(part)]
	return [part.strip() for part in text(value).split(",") if part.strip()]


def first_number(value):
	match = re.search(r"\d+", text(value))
	return match.group(0) if match else ""


def utc_time(value):
	"""Convert unix seconds/milliseconds or an ISO timestamp to XMLTV UTC."""
	if isinstance(value, (int, float)) or text(value).isdigit():
		stamp = float(value)
		if stamp > 100000000000:
			stamp /= 1000
		moment = datetime.fromtimestamp(stamp, timezone.utc)
	else:
		moment = datetime.fromisoformat(text(value).replace("Z", "+00:00"))
		if moment.tzinfo is None:
			moment = moment.replace(tzinfo=timezone.utc)
		moment = moment.astimezone(timezone.utc)
	return moment.strftime("%Y%m%d%H%M%S")


def request_json(client, method, url, attempts=5, timeout=30, **kwargs):
	"""Fetch JSON with bounded exponential backoff for network, 429 and 5xx errors."""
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
				time.sleep(min(30, 2 ** (attempt + 1)))
	raise RuntimeError("JSON request failed for %s: %s" % (url, error))


_mapping_cache = {}
_mapping_warnings = set()


def map_name(value, setting, url, language, section):
	"""Apply the add-on's optional Rytec/EIT mapping without blocking a guide."""
	value = text(value)
	if setting not in ("rytec", "eit") or not value:
		return value
	try:
		if url not in _mapping_cache:
			_mapping_cache[url] = request_json(requests, "get", url)
		mapping = _mapping_cache[url].get(section, {}).get(language.upper(), {})
		mapped = mapping.get(value)
		warning_key = (url, section, language)
		if mapped is None and warning_key not in _mapping_warnings:
			_mapping_warnings.add(warning_key)
			xbmc.log('[EPG Grabber] Missing entries in the %s mapping for %s' % (section, language.upper()), xbmc.LOGWARNING)
		return text(mapped if mapped is not None else value)
	except Exception as exc:
		xbmc.log("[EPG Grabber] Mapping unavailable (%s): %s" % (section, exc), xbmc.LOGWARNING)
		return value


def _xml_text(value):
	return escape(text(value), {'"': "&quot;"})


def render_programme(programme, episode_format="onscreen", language="de"):
	if not (programme.title and programme.start and programme.stop and programme.channel):
		return ""
	desc = text(programme.desc).replace("<br/>", "\n").replace("<br />", "\n")
	if programme.rating_mapper and desc:
		parts = ["(%s)" % programme.country if programme.country else "", programme.date,
			"• S%s" % programme.season if programme.season else "",
			"E%s" % programme.episode if programme.episode else "",
			"• FSK %s" % programme.age_rating if programme.age_rating else ""]
		header = " ".join(" ".join(parts).split())
		if header:
			desc = header + "\n" + desc

	out = ['\n\t<programme start=%s stop=%s channel=%s>\n' %
		(quoteattr(programme.start + " +0000"), quoteattr(programme.stop + " +0000"), quoteattr(programme.channel)),
		'\t\t<title lang=%s>%s</title>\n' % (quoteattr(language), _xml_text(programme.title))]
	if programme.subtitle:
		out.append('\t\t<sub-title lang=%s>%s</sub-title>\n' % (quoteattr(language), _xml_text(programme.subtitle)))
	if desc:
		out.append('\t\t<desc lang=%s>%s</desc>\n' % (quoteattr(language), _xml_text(desc)))
	credits = (("director", programme.directors), ("actor", programme.actors), ("producer", programme.producers))
	if any(names for _, names in credits):
		out.append("\t\t<credits>\n")
		for tag, names in credits:
			out.extend("\t\t\t<%s>%s</%s>\n" % (tag, _xml_text(name), tag) for name in names if text(name))
		out.append("\t\t</credits>\n")
	if programme.date:
		out.append("\t\t<date>%s</date>\n" % _xml_text(programme.date))
	genres = programme.genres if isinstance(programme.genres, (list, tuple)) else split_names(programme.genres)
	out.extend('\t\t<category lang=%s>%s</category>\n' % (quoteattr(language), _xml_text(genre)) for genre in genres if text(genre))
	for category_language, category in programme.other_categories:
		if text(category):
			out.append('\t\t<category lang=%s>%s</category>\n' % (quoteattr(category_language), _xml_text(category)))
	if programme.orig_language:
		out.append("\t\t<orig-language>%s</orig-language>\n" % _xml_text(programme.orig_language))
	if programme.picture:
		out.append("\t\t<icon src=%s/>\n" % quoteattr(text(programme.picture)))
	if programme.country:
		out.append("\t\t<country>%s</country>\n" % _xml_text(programme.country))
	season, episode = first_number(programme.season), first_number(programme.episode)
	if season or episode:
		if episode_format == "xmltv_ns":
			out.append('\t\t<episode-num system="xmltv_ns">%s . %s . </episode-num>\n' %
				(str(int(season) - 1) if season else "0", str(int(episode) - 1) if episode else "0"))
		elif episode_format == "onscreen":
			label = " ".join(value for value in ("S" + season if season else "", "E" + episode if episode else "") if value)
			out.append('\t\t<episode-num system="onscreen">%s</episode-num>\n' % _xml_text(label))
	if programme.aspect or programme.quality:
		out.append("\t\t<video>%s%s</video>\n" % (
			"<aspect>%s</aspect>" % _xml_text(programme.aspect) if programme.aspect else "",
			"<quality>%s</quality>" % _xml_text(programme.quality) if programme.quality else ""))
	if programme.stereo:
		out.append("\t\t<audio><stereo>%s</stereo></audio>\n" % _xml_text(programme.stereo))
	if programme.new:
		out.append("\t\t<new />\n")
	out.extend("\t\t<subtitles type=%s />\n" % quoteattr(kind) for kind in programme.subtitle_types)
	if programme.age_rating:
		out.append("\t\t<rating><value>%s</value></rating>\n" % _xml_text(programme.age_rating))
	if programme.star_rating:
		try:
			out.append('\t\t<star-rating system="IMDb"><value>%s/10</value></star-rating>\n' % (float(programme.star_rating) / 10))
		except (TypeError, ValueError):
			pass
	out.append("\t</programme>\n")
	return "".join(out)


class Provider:
	"""Shared provider lifecycle; adapters only supply channel and schedule parsing."""
	def __init__(self, key, title, get_channels, get_programmes, language="de", map_channel=None, channel_icon=None):
		self.key, self.title = key, title
		self.get_channels, self.get_programmes = get_channels, get_programmes
		self.language, self.map_channel = language, map_channel or (lambda item: text(item.get("name")))
		self.channel_icon = channel_icon or (lambda item: (item.get("pictures") or [{}])[0].get("href", ""))
		self.selected_path = os.path.join(DATA_PATH, "chlist_%s_selected.json" % key)

	def selected(self):
		try:
			with open(self.selected_path, "r", encoding="utf-8") as source:
				channels = json.load(source).get("channellist", [])
			return [item for item in channels if item.get("contentId") is not None]
		except (OSError, ValueError, TypeError):
			return []

	def select(self):
		os.makedirs(DATA_PATH, exist_ok=True)
		if not os.path.exists(self.selected_path):
			with open(self.selected_path, "w", encoding="utf-8") as target:
				json.dump({"channellist": []}, target)
		try:
			available = {"channellist": self.get_channels()}
			with open(self.selected_path, "r", encoding="utf-8") as source:
				previous = json.load(source)
			chosen = channel_selector.select_channels(self.title, available, previous)
			if chosen is not None:
				with open(self.selected_path, "w", encoding="utf-8") as target:
					json.dump(chosen, target, indent=2, ensure_ascii=False)
				if chosen.get("channellist"):
					xbmcgui.Dialog().ok(self.title, ADDON.getLocalizedString(32402))
				else:
					xbmcgui.Dialog().ok(self.title, ADDON.getLocalizedString(32403))
		except Exception as exc:
			xbmc.log("[%s] Channel selection failed: %s" % (self.title, exc), xbmc.LOGERROR)

	def startup(self):
		try:
			if not os.path.exists(self.selected_path):
				os.makedirs(DATA_PATH, exist_ok=True)
				with open(self.selected_path, "w", encoding="utf-8") as target:
					json.dump({"channellist": []}, target)
			if not self.selected():
				if not xbmcgui.Dialog().yesno(self.title, ADDON.getLocalizedString(32405)):
					return False
				self.select()
			return bool(self.selected())
		except Exception as exc:
			xbmc.log("[%s] Provider unavailable: %s" % (self.title, exc), xbmc.LOGERROR)
			return False

	def create_channels(self):
		channels = self.selected()
		xml_structure.xml_channels_start(self.title)
		for item in channels:
			channel_id = self.map_channel(item)
			icon = self.channel_icon(item)
			xml_structure.xml_channels(item.get("name", ""), channel_id, icon, self.language, item.get("channelNumber", ""))

	def create_programmes(self, rating_mapper=False):
		channels = self.selected()
		days = max(1, int(ADDON.getSetting("days_to_grab") or "1"))
		workers = min(MAX_WORKERS, max(1, len(channels)))
		xml_structure.xml_broadcast_start(self.title)
		jobs = {}
		results = {}
		with ThreadPoolExecutor(max_workers=workers) as pool:
			for item in channels:
				jobs[pool.submit(self.get_programmes, item, days)] = item
			for future in as_completed(jobs):
				item = jobs[future]
				try:
					results[id(item)] = future.result()
				except Exception as exc:
					xbmc.log("[%s] Schedule failed for %s: %s" % (self.title, item.get("name", ""), exc), xbmc.LOGERROR)
					results[id(item)] = []
		for item in channels:
			channel_id = self.map_channel(item)
			programmes = results.get(id(item), [])
			seen = set()
			ordered = []
			for programme in sorted(programmes, key=lambda row: row.start):
				if programme.start in seen:
					continue
				seen.add(programme.start)
				ordered.append(programme)
			# Fehlende/ungueltige Endzeit (z. B. 1970): Ende = Start der naechsten Sendung, sonst weglassen
			for programme, following in zip(ordered, ordered[1:] + [None]):
				if programme.stop and programme.stop > programme.start:
					continue
				programme.stop = following.start if following else ""
			for programme in ordered:
				if not programme.stop:
					continue
				programme.channel = channel_id
				programme.rating_mapper = bool(rating_mapper)
				xml_structure.epg.append(render_programme(programme, ADDON.getSetting("episode_format"), self.language))
		xbmcgui.Dialog().notification(ADDON_NAME, "%s %s" % (self.title, ADDON.getLocalizedString(32371)))

