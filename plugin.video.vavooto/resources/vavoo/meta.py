# -*- coding: utf-8 -*-
# Film- und Serien-Metadaten fuer Listen, Staffeln und Folgen.
#
# Quellen:
#  - Katalog von www.mhub.mx/tmdb: Listen (Titel, Beschreibung, Datum, Bewertung,
#    Poster, Backdrop, Genres) ohne weitere Abfrage pro Eintrag.
#  - /item/<typ>/tmdb:<id>.json: IDs (IMDb, TVDB), Besetzung, Regie, Trailer,
#    Laufzeit und bei Serien die Staffelliste, meist samt aller Folgen.
#  - /catalog/video/season_<id>_<s>.json: Folgen einer Staffel, wenn sie im Item
#    fehlen, und immer fuer die neueste Staffel.
#  - TMDb direkt, eine Abfrage pro Staffel, nur wenn mhub.mx Inhaltsangaben fehlen:
#    englische Inhaltsangaben als Rueckfall, dazu Regie, Drehbuch, Gaststars und
#    Bewertung der Folgen (liefert mhub.mx nicht).
from vavoo.utils import *

ITEM_CACHE_HOURS = 24
SEASON_CACHE_HOURS = 6
TMDB_API_KEY = "86dd18b04874d9c94afadde7993d94e3"
TRAILER_URL = "plugin://plugin.video.youtube/play/?video_id=%s"


def _img(url, size):
	"""TMDb-Bild in kleinerer Groesse statt original anfordern."""
	if url and "/t/p/original/" in url:
		return url.replace("/t/p/original/", "/t/p/%s/" % size)
	return url


def _year(date):
	return int(date[:4]) if isinstance(date, str) and len(date) >= 4 and date[:4].isdigit() else None


def _split_id(vid):
	"""'movie.123' / 'series.123' -> ('video'|'series', '123')."""
	kind, tmdb_id = str(vid).split(".", 1)
	return ("series" if kind == "series" else "video"), tmdb_id


def _trailer(videos):
	for video in videos or []:
		url = video.get("url") or ""
		match = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{6,})", url)
		if match:
			return TRAILER_URL % match.group(1)
	return None


def mhub_item(vid):
	"""Detaildaten von mhub.mx (gecacht); None, wenn nicht verfuegbar."""
	key = {"mhub_item": vid}
	ok, data = get_cache(key)
	if ok and data:
		return data
	kind, tmdb_id = _split_id(vid)
	try:
		data = mhub_tmdb_get("/item/%s/tmdb:%s.json" % (kind, tmdb_id), timeout=10, retries=1)
	except Exception:
		log("mhub item %s fehlgeschlagen: %s" % (vid, format_exc()))
		data = None
	if isinstance(data, dict) and data.get("id"):
		set_cache(key, data, ITEM_CACHE_HOURS)
		return data
	return None


def imdb_id(vid):
	item = mhub_item(vid)
	return ((item or {}).get("ids") or {}).get("imdb")


def _season_catalogs(item):
	"""Staffel-Kataloge eines Serien-Items (ohne Specials), nach Nummer sortiert."""
	seasons = [c for c in item.get("catalogs") or [] if isinstance(c.get("season"), int) and c["season"] > 0]
	return sorted(seasons, key=lambda c: c["season"])


def seasons_of(vid):
	"""Serien-Item und seine Staffel-Kataloge."""
	item = mhub_item(vid) or {}
	return item, _season_catalogs(item)


def _sorted_episodes(items):
	return sorted((i for i in items or [] if isinstance(i.get("episode"), int)), key=lambda i: i["episode"])


def _inline_episodes(item, season):
	"""Folgen einer Staffel direkt aus dem (24 h gecachten) Serien-Item, wenn sie dort vollstaendig sind.

	mhub liefert sie nicht bei jeder Serie mit (z. B. Simpsons, Game of Thrones). Die neueste
	Staffel kommt immer aus dem Staffelkatalog (6 h Cache), damit neue Folgen schneller erscheinen.
	"""
	seasons = _season_catalogs(item)
	if not seasons or season >= seasons[-1]["season"]:
		return []
	cat = next((c for c in seasons if c["season"] == season), None)
	items = _sorted_episodes(cat.get("items")) if cat else []
	return items if items and len(items) == cat.get("count") else []


def season_episodes(vid, season, item=None):
	"""Folgen einer Staffel: aus dem Serien-Item oder dem mhub-Staffelkatalog (gecacht).

	item: das bereits geladene Serien-Item, spart das erneute Lesen aus dem Cache.
	"""
	inline = _inline_episodes(item if item is not None else (mhub_item(vid) or {}), season)
	if inline:
		return inline
	_, tmdb_id = _split_id(vid)
	key = {"mhub_season": vid, "s": season}
	ok, items = get_cache(key)
	if ok and items:
		return items
	try:
		data = mhub_tmdb_get("/catalog/video/season_%s_%s.json" % (tmdb_id, season), timeout=10, retries=1) or {}
	except Exception:
		log("mhub Staffel %s/%s fehlgeschlagen: %s" % (vid, season, format_exc()))
		data = {}
	items = _sorted_episodes(data.get("items"))
	if items:
		set_cache(key, items, SEASON_CACHE_HOURS)
	return items


def _tmdb_season_request(tmdb_id, season, language):
	url = "https://api.themoviedb.org/3/tv/%s/season/%s" % (tmdb_id, season)
	params = {"language": language, "api_key": TMDB_API_KEY}
	try:
		data = request_json("GET", url, params=params, timeout=10, retries=1)
	except Exception:
		log("TMDb Staffel %s/%s (%s) fehlgeschlagen: %s" % (tmdb_id, season, language, format_exc()))
		return {}
	return data if isinstance(data, dict) and data.get("episodes") else {}


def tmdb_season_episodes(vid, season):
	"""TMDb-Daten der Folgen einer Staffel: {Folgennummer: Folge}.

	Eine Abfrage auf Deutsch; fehlen dort Inhaltsangaben, eine zweite auf
	Englisch nur zum Auffuellen.
	"""
	_, tmdb_id = _split_id(vid)
	key = {"tmdb_season": vid, "s": season}
	ok, episodes = get_cache(key)
	if ok and episodes:
		return {int(k): v for k, v in episodes.items()}
	data = _tmdb_season_request(tmdb_id, season, "de-DE")
	episodes = {e["episode_number"]: e for e in data.get("episodes") or [] if isinstance(e.get("episode_number"), int)}
	if any(not e.get("overview") for e in episodes.values()):
		english = _tmdb_season_request(tmdb_id, season, "en-US")
		for e in english.get("episodes") or []:
			own = episodes.get(e.get("episode_number"))
			if own is not None and not own.get("overview") and e.get("overview"):
				own["overview"] = e["overview"]
	if episodes:
		set_cache(key, {str(k): v for k, v in episodes.items()}, ITEM_CACHE_HOURS)
	return episodes


def _unique(names):
	out = []
	for name in names:
		if name and name not in out:
			out.append(name)
	return out


def _apply(o, infos, art, cast=None, ids=None, properties=None):
	if properties:
		o.setProperties(properties)
	o.setArt({k: v for k, v in art.items() if v})
	info_tag = ListItemInfoTag(o, "video")
	info_tag.set_info({k: v for k, v in infos.items() if v not in (None, "", [])})
	if cast:
		info_tag.set_cast(cast)
	if ids:
		info_tag.set_unique_ids({k: str(v) for k, v in ids.items() if v}, "tmdb")
	return o


def _cast(entries):
	cast = []
	for order, person in enumerate(entries or []):
		if not person.get("name"):
			continue
		entry = {"name": person["name"], "role": person.get("role") or "", "order": order}
		if person.get("image"):
			entry["thumbnail"] = _img(person["image"], "w185")
		cast.append(entry)
	return cast


def catalog_listitem(item, is_series):
	"""ListItem direkt aus einem mhub-Katalogeintrag, ohne weitere Abfrage."""
	title = item.get("name") or ""
	year = _year(item.get("releaseDate"))
	images = item.get("images") or {}
	poster = _img(images.get("poster"), "w342")
	backdrops = images.get("backdrops") or []
	fanart = _img(backdrops[0], "w1280") if backdrops else None
	infos = {
		"mediatype": "tvshow" if is_series else "movie",
		"title": title,
		"tvshowtitle": title if is_series else None,
		"plot": item.get("description"),
		"premiered": item.get("releaseDate"),
		"year": year,
		"rating": (item.get("ratings") or {}).get("tmdb"),
		"genre": item.get("genres") or [],
	}
	o = ListItem("%s (%s)" % (title, year) if year else title)
	art = {"poster": poster, "icon": poster, "thumb": poster, "fanart": fanart}
	tmdb_id = str(item.get("id", "")).split(".")[-1]
	properties = None if is_series else {"IsPlayable": "true"}
	return _apply(o, infos, art, ids={"tmdb": tmdb_id}, properties=properties)


def _series_art(item):
	images = item.get("images") or {}
	backdrops = images.get("backdrops") or []
	return {
		"poster": _img(images.get("poster"), "w342"),
		"fanart": _img(backdrops[0], "w1280") if backdrops else None,
		"clearlogo": images.get("logo"),
	}


def season_listitem(item, season):
	"""ListItem fuer eine Staffel aus Serien-Item und Staffel-Katalog."""
	series_art = _series_art(item)
	poster = _img((season.get("images") or {}).get("poster"), "w342") or series_art["poster"]
	infos = {
		"mediatype": "season",
		"title": season.get("name") or "Staffel %s" % season["season"],
		"tvshowtitle": item.get("name"),
		"season": season["season"],
		"plot": item.get("description"),
		"premiered": season.get("releaseDate"),
		"aired": season.get("releaseDate"),
		"year": _year(season.get("releaseDate")),
		"rating": (season.get("ratings") or {}).get("tmdb"),
		"genre": item.get("genres") or [],
		"trailer": _trailer(item.get("videos")),
	}
	art = dict(series_art, poster=poster, icon=poster, thumb=poster)
	properties = {"TotalEpisodes": str(season.get("count") or "")}
	return _apply(ListItem(infos["title"]), infos, art, cast=_cast(item.get("cast")), ids=item.get("ids"), properties=properties)


def episode_listitem(item, episode, tmdb_episode):
	"""ListItem fuer eine Folge: mhub-Folge, ergaenzt um TMDb-Daten, falls abgefragt."""
	tmdb_episode = tmdb_episode or {}
	series_art = _series_art(item)
	s, e = episode["season"], episode["episode"]
	title = episode.get("name") or tmdb_episode.get("name") or "Staffel %s Episode %s" % (s, e)
	thumb = _img((episode.get("images") or {}).get("thumbnail"), "w300")
	crew = tmdb_episode.get("crew") or []
	director = _unique(c.get("name") for c in crew if c.get("job") == "Director")
	writer = _unique(c.get("name") for c in crew if c.get("department") == "Writing")
	guests = [{"name": g["name"], "role": g.get("character") or "", "image": "https://image.tmdb.org/t/p/original%s" % g["profile_path"] if g.get("profile_path") else None}
		for g in tmdb_episode.get("guest_stars") or [] if g.get("name")]
	runtime = episode.get("runtime") or (tmdb_episode.get("runtime") or 0) * 60
	infos = {
		"mediatype": "episode",
		"title": title,
		"tvshowtitle": item.get("name"),
		"season": s,
		"episode": e,
		"plot": episode.get("description") or tmdb_episode.get("overview"),
		"aired": episode.get("releaseDate") or tmdb_episode.get("air_date"),
		"premiered": episode.get("releaseDate") or tmdb_episode.get("air_date"),
		"year": _year(episode.get("releaseDate") or tmdb_episode.get("air_date")),
		"duration": runtime or None,
		"rating": tmdb_episode.get("vote_average"),
		"votes": tmdb_episode.get("vote_count"),
		"director": director,
		"writer": writer,
		"genre": item.get("genres") or [],
	}
	art = dict(series_art, thumb=thumb or series_art["fanart"], icon=thumb or series_art["poster"])
	o = ListItem("S%sxE%s %s" % (s, e, title), title)
	return _apply(o, infos, art, cast=_cast((item.get("cast") or []) + guests), ids=item.get("ids"), properties={"IsPlayable": "true"})
