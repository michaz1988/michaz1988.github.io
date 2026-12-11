# -*- coding: utf-8 -*-
from vavoo.utils import *

urllib3.disable_warnings()

_TMDB_GENRE_IDS = {
	"Abenteuer": "12",
	"Fantasy": "14",
	"Animation": "16",
	"Drama": "18",
	"Horror": "27",
	"Action": "28",
	"Komödie": "35",
	"Historie": "36",
	"Western": "37",
	"Thriller": "53",
	"Krimi": "80",
	"Dokumentarfilm": "99",
	"Science Fiction": "878",
	"Mystery": "9648",
	"Musik": "10402",
	"Liebesfilm": "10749",
	"Familie": "10751",
	"Kriegsfilm": "10752",
	"Action & Adventure": "10759",
	"Kids": "10762",
	"News": "10763",
	"Reality": "10764",
	"Sci-Fi & Fantasy": "10765",
	"Soap": "10766",
	"Talk": "10767",
	"War & Politics": "10768",
	"TV-Film": "10770",
}

# Genre-Icons (resources/art bzw. Skin) nach Genre-Name; unbekannte Namen -> DefaultGenre
_GENRE_ICONS = {
	"Action": "Action", "Abenteuer": "Adventure", "Action & Adventure": "Adventure", "Animation": "Animation",
	"Komödie": "Comedy", "Krimi": "Crime", "Dokumentarfilm": "Documentary", "Drama": "Drama", "Familie": "Family",
	"Kids": "Children", "Fantasy": "Fantasy", "Historie": "History", "Horror": "Horror", "Musik": "Music",
	"Mystery": "Mystery", "News": "News", "Reality": "Reality-TV", "Liebesfilm": "Romance",
	"Science Fiction": "Sci-Fi", "Sci-Fi & Fantasy": "Sci-Fi", "Soap": "Sitcom", "Talk": "Biography",
	"TV-Film": "Mini-Series", "Thriller": "Thriller", "Kriegsfilm": "War", "War & Politics": "War", "Western": "Western",
}
# Rueckfall, wenn das mhub-Manifest nicht erreichbar ist
_MOVIE_GENRES = ["Action", "Abenteuer", "Animation", "Komödie", "Krimi", "Dokumentarfilm", "Drama", "Familie", "Fantasy", "Historie",
	"Horror", "Musik", "Mystery", "Liebesfilm", "Science Fiction", "TV-Film", "Thriller", "Kriegsfilm", "Western"]
_SERIES_GENRES = ["Action & Adventure", "Animation", "Komödie", "Krimi", "Dokumentarfilm", "Drama", "Familie", "Kids", "Mystery",
	"News", "Reality", "Sci-Fi & Fantasy", "Soap", "Talk", "War & Politics", "Western"]
# TMDb-Trends kennen keine Filter: mit Genre/Jahr/Sprache nur diese Sortierungen
_FILTER_SORTS = ("popularity", "releaseDate")

def menu(params):
	set_content("files")
	addDir2("Live", "DefaultAddonPVRClient", "live")
	addDir2("Filme", "DefaultMovies", "indexMovie")
	addDir2("Serien", "DefaultTVShows", "indexSerie")
	end()

def indexMovie(params):
	set_content("movies")
	addDir2("Beliebte Filme", "DefaultMovies", "show", id="movie.popular")
	addDir2("Angesagte Filme", "DefaultMovies", "show", id="movie.trending")
	addDir2("Angesagte Filme der Woche", "DefaultMovies", "show", id="movie.trending", sort="trendingWeek", title="Angesagte Filme der Woche")
	addDir2("Deutsche Filme", "DefaultMovies", "show", id="movie.popular", lang="de", title="Deutsche Filme")
	addDir2("Neue deutsche Filme", "DefaultRecentlyAddedMovies", "show", id="movie.popular", sort="releaseDate", lang="de", title="Neue deutsche Filme")
	addDir2("Genres", "DefaultGenre", "genres", id="movie.popular")
	addDir2("Nach Jahr", "DefaultYear", "years", id="movie.popular")
	addDir2("Suche", "DefaultAddonsSearch", "search", id="movie.popular")
	addDir2("Personensuche", "DefaultActor", "person_search", id="person")
	end()

def indexSerie(params):
	set_content("tvshows")
	addDir2("Beliebte Serien", "DefaultTVShows", "show", id="series.popular")
	addDir2("Angesagte Serien", "DefaultTVShows", "show", id="series.trending")
	addDir2("Angesagte Serien der Woche", "DefaultTVShows", "show", id="series.trending", sort="trendingWeek", title="Angesagte Serien der Woche")
	addDir2("Deutsche Serien", "DefaultTVShows", "show", id="series.popular", lang="de", title="Deutsche Serien")
	addDir2("Genres", "DefaultGenre", "genres", id="series.popular")
	addDir2("Nach Jahr", "DefaultYear", "years", id="series.popular")
	addDir2("Suche", "DefaultAddonsSearch", "search", id="series.popular")
	addDir2("Personensuche", "DefaultActor", "person_search", id="person")
	end()

def live(params):
	try: lines = json.loads(getSetting("favs"))
	except (TypeError, ValueError):
		lines = []
	if len(lines)>0: addDir2("Live - Favoriten", "DefaultAddonPVRClient", "favchannels")
	addDir2("Live - Alle", "DefaultAddonPVRClient", "channels")
	addDir2("Live - A bis Z", "DefaultAddonPVRClient", "a_z_tv")
	addDir2("Live - Gruppen", "DefaultAddonPVRClient", "group_tv")
	end()

def group_tv(params):
	if params.get("type")=="vavoo":
		from vavoo.vavoo_tv import vavoo_groups
		gruppen, hash = vavoo_groups()
		for group in gruppen: 
			addDir2(group.encode().decode("ascii", errors="ignore"), "DefaultAddonPVRClient", "channels", type="vavoo", group=group)
	elif params.get("type")=="stalker":
		from vavoo.stalker import StalkerPortal
		portal = StalkerPortal(get_cache_or_setting("stalkerurl"), get_cache_or_setting("mac"))
		gruppen = portal.genres()
		for title, groupid in  gruppen.items():
			addDir2(title.encode().decode("ascii", errors="ignore"), "DefaultAddonPVRClient", "channels", type="stalker", group=groupid)
	elif params.get("type")=="lite":
		from vavoo import vjlive
		vjlive.channels(None, "lite", None)
		return
	else:
		active_sources = []
		if getSetting("vavoo") == "true":
			active_sources.append(("VAVOO - GRUPPEN", "vavoo"))
		if getSetting("stalker") == "true":
			active_sources.append(("STALKER - GRUPPEN", "stalker"))
		if getSetting("lite") == "true":
			active_sources.append(("LITETV - ALLE SENDER", "lite"))

		if len(active_sources) > 1:
			for title, stype in active_sources:
				addDir2(title, "DefaultAddonPVRClient", "group_tv", type=stype)
		elif len(active_sources) == 1:
			group_tv({"type": active_sources[0][1]})
			return
		else:
			return
	end()

def a_z_tv(params):
	from collections import defaultdict
	from vavoo import vjlive
	results = vjlive.getchannels()
	res = defaultdict(dict)
	for key, val in results.items():
		prefix, number = key[:1].upper() if key[:1].isalpha() else "#", key
		res[prefix][number] = val
	res = dict(sorted(res.items()))
	for key, val in res.items():
		addDir2(key, "DefaultAddonPVRClient", "channels", items=json.dumps(val))
	end()

def _catalog_kind(params):
	"""'series', 'movie' oder 'mixed' (Personen-Kataloge mischen Filme und Serien)."""
	vid = params["id"]
	if vid == "person":
		return "mixed"
	return "series" if vid.startswith("series") or vid == "tmdb.series" else "movie"

def _item_context(urlparams):
	"""Kontextmenue eines Titels: Empfohlen, Aehnlich, Besetzung (Kataloge von mhub.mx)."""
	vid, name = urlparams["id"], urlparams.get("n") or ""
	kind, tmdb_id = vid.split(".", 1)
	mtype = "series" if kind == "series" else "movie"
	base = {"action": "show", "id": "%s.catalog" % mtype}
	update = lambda p: "Container.Update(%s)" % url_for(p)
	return [
		("Empfohlen", update(dict(base, catalog="recommendations_%s_%s" % (mtype, tmdb_id), title="Empfohlen: %s" % name))),
		("Ähnlich", update(dict(base, catalog="similar_%s_%s" % (mtype, tmdb_id), title="Ähnlich: %s" % name))),
		("Besetzung", update({"action": "cast", "id": vid, "title": name})),
	]

def show(params):
	kind = _catalog_kind(params)
	data = catalog_list(params)
	next, data = data["next"], data["data"]
	noun = "Serien" if kind == "series" else "Filme"
	cat = params.get("title") or params.get("genre") or ("Suchergebnisse" if params.get("search") else ("Beliebte %s" % noun if "popular" in params["id"] else "Angesagte %s" % noun))
	set_content({"series": "tvshows", "movie": "movies"}.get(kind, "videos"))
	set_category(cat)
	paramslist = [{"action": "get" if e["id"].startswith("movie") else "seasons", "id": e["id"], "n": e["name"]} for e in data]
	if extra_infos():
		# Vollstaendige TMDb-Daten: eine Abfrage pro Eintrag (gecacht).
		with ThreadPoolExecutor(max_workers=min(10, max(len(paramslist), 1))) as executor:
			future_to_url = {executor.submit(createListItem, urlparams): urlparams for urlparams in paramslist}
			items = [(future_to_url[f], f.result()) for f in as_completed(future_to_url)]
	else:
		# Direkt aus den Katalogdaten von mhub.mx, ohne Abfrage pro Eintrag.
		from vavoo import meta
		items = [(urlparams, meta.catalog_listitem(e, urlparams["action"] == "seasons")) for urlparams, e in zip(paramslist, data)]
	for urlparams, o in items:
		if not o:
			continue
		isFolder = o.getProperty("IsPlayable") != "true"
		cm = _item_context(urlparams)
		if not isFolder:
			cm.insert(0, ("Manuelle Stream Auswahl", "RunPlugin(%s&manual=true)" % url_for(urlparams)))
		o.addContextMenuItems(cm)
		add(urlparams, o, isFolder)
	if next is not None:
		next_params = dict(params)
		next_params.update({"action": "show", "cursor": next})
		addDir(">>> Weiter", next_params)
	end()

def catalog_list(params):
	kind = _catalog_kind(params)
	media_type = "series" if kind == "series" else "movie"
	qparams = {}
	if params.get("catalog"):
		# Empfohlen/Aehnlich/Person: fertige Kataloge ohne Sortierung und Filter
		path = "/catalog/%s/%s.json" % ("series" if kind == "series" else "video", params["catalog"])
	else:
		path = "/catalog/series/series.json" if kind == "series" else "/catalog/video/movie.json"
		if params.get("search"):
			qparams["search"] = params["search"]
		else:
			if params.get("genre"):
				g = str(params["genre"])
				gid = g if g.isdigit() else _TMDB_GENRE_IDS.get(g)
				if gid:
					qparams["filter[genre]"] = gid
			if params.get("year"):
				qparams["filter[year]"] = str(params["year"])
			if params.get("lang"):
				qparams["filter[with_original_language]"] = str(params["lang"])
			sort = params.get("sort") or ("trendingDay" if "trending" in params["id"] else "popularity")
			if len(qparams) and sort not in _FILTER_SORTS:
				sort = "popularity"
			qparams["sort"] = sort
	cursor = params.get("cursor")
	if cursor not in (None, "", "None"):
		qparams["cursor"] = str(cursor)
	req = mhub_tmdb_get(path, params=qparams, timeout=10, retries=1) or {}
	items = req.get("items", req.get("data", []))
	result = []
	for item in items:
		item = dict(item)
		ids = item.get("ids") or {}
		# mhub nennt Filme "video"; in Personen-Katalogen stehen Filme und Serien gemischt
		item_type = {"video": "movie", "movie": "movie", "series": "series"}.get(item.get("type"), media_type)
		item_id = str(item.get("id") or ids.get("tmdb") or ids.get("tmdb_id") or item.get("tmdbId") or item.get("tmdb_id") or "")
		for prefix in ("tmdb.movie.", "tmdb.series.", "tmdb:movie:", "tmdb:series:", "tmdb:", "tmdb."):
			if item_id.startswith(prefix):
				item_id = item_id[len(prefix):]
				break
		if item_id.isdigit():
			item_id = "%s.%s" % (item_type, item_id)
		if not item_id.startswith(("movie.", "series.")):
			continue
		item["id"] = item_id
		item["name"] = item.get("name", item.get("title", ""))
		result.append(item)
	return {"data": result, "next": req.get("nextCursor")}

def search(params):
	type = "SERIEN" if params["id"].startswith("serie") else "FILM"
	cacheOk, history = get_cache("seriesearch" if type == "SERIEN" else "moviesearch")
	if not cacheOk: history = {}
	if not history or params.get("newsearch"):
		a = list(history.keys())[-1] if history else ""
		heading="VAVOO.TO - %s SUCHE" % type
		kb = xbmc.Keyboard(a, heading, False)
		kb.doModal()
		if (kb.isConfirmed()):
			query = kb.getText().strip()
			if not query:
				return
			para = {"id": "tmdb.series" if type == "SERIEN" else "tmdb.movie", "search": query}
			history[query] = para
			set_cache("seriesearch" if type == "SERIEN" else "moviesearch", history, False)
			show(para)
		else: return
	else:
		addDir2("Neue Suche", "DefaultAddonsSearch", "search", id=params["id"], newsearch=True)
		for a in history:
			cm = [("Suchverlauf löschen", "RunPlugin(%s?action=delete_search&id=%s)" % (sys.argv[0], params["id"])), ("Suche löschen", "RunPlugin(%s?action=delete_search&id=%s&single=%s)" % (sys.argv[0], params["id"], a))]
			search_params = history[a]
			if isinstance(search_params, dict):
				addDir2(a, "DefaultAddonsSearch", "show", context=cm, **search_params)
			else:
				addDir2(a, "DefaultAddonsSearch", "show", context=cm, id=search_params)
		end()

def _catalog_filter_values(kind, filter_id):
	"""Filterwerte (Genre, Jahr) aus dem mhub-TMDb-Manifest, 24 h gecacht; [] wenn nicht erreichbar."""
	cacheOk, filters = get_cache("mhub_tmdb_filters")
	if not cacheOk or not isinstance(filters, dict):
		filters = {}
		try:
			manifest = mhub_tmdb_get("/mhub-addon.json", timeout=6, retries=0) or {}
			for c in manifest.get("catalogs") or []:
				if not isinstance(c, dict): continue
				features = c.get("features") or {}
				filters[c.get("id")] = {f.get("id"): f.get("values") or [] for f in features.get("filter") or [] if isinstance(f, dict)}
		except Exception:
			log("mhub-Manifest fehlgeschlagen:\n%s" % format_exc())
		if filters:
			set_cache("mhub_tmdb_filters", filters, 24)
	values = (filters.get(kind) or {}).get(filter_id) or []
	return [v for v in values if isinstance(v, dict) and v.get("id") and v.get("name")]

def genres(params):
	kind = "series" if params["id"].startswith("serie") else "movie"
	values = _catalog_filter_values(kind, "genre")
	if not values:
		values = [{"id": _TMDB_GENRE_IDS[n], "name": n} for n in (_SERIES_GENRES if kind == "series" else _MOVIE_GENRES)]
	for v in values:
		addDir2(v["name"], _GENRE_ICONS.get(v["name"], "DefaultGenre"), "show", id=params["id"], genre=str(v["id"]), title=v["name"])
	end()

def years(params):
	kind = "series" if params["id"].startswith("serie") else "movie"
	noun = "Serien" if kind == "series" else "Filme"
	values = [str(v["id"]) for v in _catalog_filter_values(kind, "year") if str(v["id"]).isdigit()]
	if not values:
		values = [str(y) for y in range(time.localtime().tm_year, 1899, -1)]
	for year in values:
		addDir2(year, "DefaultYear", "show", id=params["id"], year=year, title="%s %s" % (noun, year))
	end()

def person_search(params):
	cacheOk, history = get_cache("personsearch")
	if not cacheOk or not isinstance(history, dict): history = {}
	if not history or params.get("newsearch"):
		last = list(history.keys())[-1] if history else ""
		kb = xbmc.Keyboard(last, "VAVOO.TO - PERSONENSUCHE", False)
		kb.doModal()
		if not kb.isConfirmed():
			return
		query = kb.getText().strip()
		if not query:
			return
		history.pop(query, None)
		history[query] = {"id": "person", "search": query}
		set_cache("personsearch", history, False)
		persons({"id": "person", "search": query})
	else:
		addDir2("Neue Suche", "DefaultAddonsSearch", "person_search", id="person", newsearch=True)
		for query in history:
			cm = [("Suchverlauf löschen", "RunPlugin(%s?action=delete_search&id=person)" % sys.argv[0]),
				("Suche löschen", "RunPlugin(%s?action=delete_search&id=person&single=%s)" % (sys.argv[0], quote_plus(query)))]
			addDir2(query, "DefaultActor", "persons", context=cm, id="person", search=query)
		end()

def _person_dir(name, image, catalog_id, label=None, plot=None):
	"""Ordner fuer eine Person: oeffnet ihre Filme und Serien (mhub-Katalog person_<id>)."""
	o = ListItem(label or name)
	if image:
		from vavoo import meta
		image = meta._img(image, "w185")
		o.setArt({"icon": image, "thumb": image, "poster": image})
	else:
		o.setArt({"icon": "DefaultActor.png", "thumb": "DefaultActor.png"})
	ListItemInfoTag(o, "video").set_info({"title": name, "plot": plot or " "})
	add({"action": "show", "id": "person", "catalog": catalog_id, "title": name}, o, True)

def persons(params):
	set_content("videos")
	set_category("Personen: %s" % params.get("search", ""))
	qparams = {"search": params["search"]}
	if params.get("cursor") not in (None, "", "None"):
		qparams["cursor"] = params["cursor"]
	res = mhub_tmdb_get("/catalog/page/person.json", params=qparams, timeout=10, retries=1) or {}
	seen = set()
	for p in res.get("items") or []:
		catalog_id = (p.get("directory") or {}).get("catalogId")
		if not catalog_id or catalog_id in seen or not p.get("name"):
			continue
		seen.add(catalog_id)
		_person_dir(p["name"], (p.get("images") or {}).get("poster"), catalog_id)
	if res.get("nextCursor"):
		addDir(">>> Weiter", dict(params, action="persons", cursor=res["nextCursor"]))
	end()

def cast(params):
	"""Regie, Drehbuch/Idee und Besetzung eines Titels; jede Person oeffnet ihre Filme und Serien."""
	from vavoo import meta
	item = meta.mhub_item(params["id"]) or {}
	set_content("videos")
	set_category("Besetzung: %s" % (params.get("title") or item.get("name") or ""))
	people = {} # Reihenfolge: Regie, Drehbuch, Besetzung
	groups = (("director", "Regie"), ("author", "Drehbuch" if params["id"].startswith("movie") else "Idee"), ("cast", None))
	for key, job in groups:
		for p in item.get(key) or []:
			catalog_id = (p.get("directory") or {}).get("catalogId")
			if not catalog_id or not p.get("name"):
				continue
			entry = people.setdefault(catalog_id, {"name": p["name"], "image": p.get("image"), "roles": []})
			role = job or p.get("role")
			if role and role not in entry["roles"]:
				entry["roles"].append(role)
	if not people:
		showFailedNotification("Keine Besetzung gefunden")
		return
	for catalog_id, p in people.items():
		roles = ", ".join(p["roles"])
		label = "%s [COLOR gray](%s)[/COLOR]" % (p["name"], roles) if roles else p["name"]
		_person_dir(p["name"], p["image"], catalog_id, label=label, plot=roles)
	end()

def extra_infos():
	"""Einstellung "Extra Infos": vollstaendige TMDb-Daten statt mhub.mx."""
	return getSetting("extra_infos") == "true"

def seasons(params):
	if extra_infos():
		return _seasons_tmdb(params)
	from vavoo import meta
	set_content("seasons")
	set_category("Staffeln")
	item, _seasons = meta.seasons_of(params["id"])
	if not _seasons:
		showFailedNotification("Keine Staffeln gefunden")
		return
	if len(_seasons) == 1:
		params["s"] = str(_seasons[0]["season"])
		return episodes(params)
	params["action"] = "episodes"
	for season in _seasons:
		params["s"] = str(season["season"])
		add(params, meta.season_listitem(item, season), True)
	end()

def episodes(params):
	if extra_infos():
		return _episodes_tmdb(params)
	from vavoo import meta
	set_content("episodes")
	set_category("Staffel %s/Episoden" % params["s"])
	season = int(params["s"])
	item = meta.mhub_item(params["id"]) or {}
	_episodes = meta.season_episodes(params["id"], season)
	if not _episodes:
		showFailedNotification("Keine Episoden gefunden")
		return
	# TMDb nur, wenn mhub Inhaltsangaben fehlen (mhub hat nur die deutschen; TMDb faellt auf Englisch zurueck)
	tmdb_episodes = meta.tmdb_season_episodes(params["id"], season) if any(not e.get("description") for e in _episodes) else {}
	params["action"] = "get"
	for episode in _episodes:
		params["e"] = str(episode["episode"])
		o = meta.episode_listitem(item, episode, tmdb_episodes.get(episode["episode"]))
		o.addContextMenuItems([("Manuelle Stream Auswahl", "RunPlugin(%s&manual=true)" % url_for(params))])
		add(params, o)
	end()

def _seasons_tmdb(params):
	set_content("seasons")
	set_category("Staffeln")
	_seasons = get_meta(params)["seasons"]
	if len(_seasons) == 1:
		params["s"] = "1"
		return _episodes_tmdb(params)
	params["action"] = "episodes"
	for season in _seasons:
		params["s"] = str(season["season_number"])
		o = createListItem(params)
		add(params, o, True)
	end()

def _episodes_tmdb(params):
	set_content("episodes")
	set_category("Staffel %s/Episoden" %params["s"])
	_episodes = get_meta(params)["infos"]["sortepisode"]
	params["action"], i = "get", 1
	while i <= _episodes:
		params["e"] = str(i)
		o = createListItem(params)
		o.addContextMenuItems([("Manuelle Stream Auswahl", "RunPlugin(%s&manual=true)" % url_for(params))])
		add(params, o)
		i+=1
	end()

def _mirror_url(mirror):
	return mirror.get("url") if isinstance(mirror, dict) else str(mirror or "")

def _mhub_url_variants(url):
	"""Link wie geliefert, dann als /e/<id> und /d/<id>: mhub kennt je nach Hoster nur manche Formen
	(VOE und Vidsonic sicher nur /e/, Doodstream /e/ und /w/, Filemoon /d/ und /e/)."""
	variants = [url]
	p = urlparse(url)
	m = re.match(r"^/(?:[A-Za-z]{1,5}/)?([^/]+)/?$", p.path)
	if m:
		for prefix in ("e", "d"):
			variant = "%s://%s/%s/%s" % (p.scheme, p.netloc, prefix, m.group(1))
			if variant not in variants: variants.append(variant)
	return variants

def _resolve_mhub_vod(mirror):
	"""Aufloesung wie in der APK: geil.to/vod/resolve inkl. clientFetch-Kette."""
	url = _mirror_url(mirror)
	if not url or not vod_can_resolve(url):
		return None
	for variant in _mhub_url_variants(url):
		try:
			res = mhub_geil_get("vod", "/resolve", params={"url": variant}, timeout=10, retries=1)
		except Exception:
			log(format_exc())
			return None # mhub nicht erreichbar: weitere Formen wuerden nur auf dasselbe Zeitlimit warten
		resolved = _mhub_vod_result(mirror, res)
		if resolved:
			xbmc.log("VAVOOTO: Ueber mhub aufgeloest: %s -> %s" % (variant, resolved), xbmc.LOGINFO)
			return resolved
	return None

def _mhub_vod_result(mirror, res):
	try:
		if isinstance(res, dict) and res.get("url"):
			resolved = res["url"]
			if isinstance(mirror, dict):
				mirror["resolved_format"] = str(res.get("format") or "").lower()
				if isinstance(res.get("subtitles"), list):
					mirror["resolved_subtitles"] = res["subtitles"]
			raw_headers = res.get("headers") or (mirror.get("headers") if isinstance(mirror, dict) else None)
			if isinstance(raw_headers, dict) and raw_headers and "|" not in resolved:
				norm_headers = {}
				for k, v in raw_headers.items():
					norm_key = "-".join(p.capitalize() for p in str(k).split("-"))
					norm_headers[norm_key] = str(v)
				if "User-Agent" not in norm_headers:
					norm_headers["User-Agent"] = BROWSER_UA
				resolved += append_headers(norm_headers)
			return resolved
	except Exception:
		log(format_exc())
	return None

def _resolve_with_resolveurl(mirror):
	if resolveurl is None:
		return None
	url = _mirror_url(mirror)
	if not url:
		return None
	try:
		resolved = resolveurl.resolve(url)
		if resolved: return resolved
	except Exception:
		log(format_exc())
	return None

def resolve(mirror):
	log(mirror, header="Try to resolve:")
	mhub = lambda: _resolve_mhub_vod(mirror) # loggt selbst, mit welcher Link-Form es geklappt hat
	def resolveurl():
		url = _resolve_with_resolveurl(mirror)
		if url: xbmc.log("VAVOOTO: Ueber ResolveURL aufgeloest: %s -> %s" % (_mirror_url(mirror), url), xbmc.LOGINFO)
		return url
	mode = getSetting("vod_resolver") or "0"
	if mode == "1":
		return mhub()
	if mode == "2":
		return resolveurl() or mhub()
	return mhub() or resolveurl()

def checkstream(url):
	if not url: return
	log(url, header="Checking Stream:")
	res = None
	try:
		newurl, headers = url, {}
		if "|" in newurl:
			newurl, raw_headers = newurl.split("|", 1)
			headers = dict(parse_qsl(raw_headers))
		if not any(k.lower() == "user-agent" for k in headers):
			headers["User-Agent"] = BROWSER_UA
		is_hls = ".m3u8" in newurl.lower()
		res = request("GET", newurl, headers=headers, stream=True, timeout=(4, 6), retries=(1 if is_hls else 0), verify=False)
		res.raise_for_status()
		ctype = res.headers.get("Content-Type", "").lower()
		chunk = next(res.iter_content(2048), b"")
		if not chunk:
			raise Exception("Leerer Stream")
		head = chunk.lstrip()[:15].lower()
		if head.startswith((b"<!doctype", b"<html", b"<head", b"<body")):
			raise Exception("HTML statt Videodatei")
		is_hls_body = b"#EXTM3U" in chunk[:512]
		if is_hls or "mpegurl" in ctype:
			if not is_hls_body:
				raise Exception("Ungueltige HLS-Playlist")
		elif "text" in ctype and not is_hls_body:
			raise Exception("Keine Videodatei")
	except Exception:
		log(format_exc())
		return
	else:
		return url
	finally:
		if res is not None:
			res.close()

def _vod_resource_targets(params, resource_prefix):
	tmdb_id = str(params["id"]).split(".")[1]
	if params.get("e"):
		return [("%s/tmdb:%s:%s:%s.json" % (resource_prefix, tmdb_id, params["s"], params["e"]), None)]
	targets = []
	imdb_id = None
	cacheOk, cached = get_cache({"id": params["id"]})
	if cacheOk and isinstance(cached, dict):
		imdb_id = (cached.get("external_ids") or {}).get("imdb_id") or cached.get("imdb_id")
	if not imdb_id:
		from vavoo import meta
		imdb_id = meta.imdb_id(params["id"])
	if imdb_id:
		targets.append(("%s/imdb:%s.json" % (resource_prefix, imdb_id), {"ids": "tmdb:%s" % tmdb_id}))
	targets.append(("%s/tmdb:%s.json" % (resource_prefix, tmdb_id), None))
	return targets

def get_subtitles(params):
	sub_cache_key = {
		"site": "vavoo_sub",
		"id": params["id"],
		"s": str(params.get("s", "")),
		"e": str(params.get("e", "")),
	}
	cacheOk, cached_subs = get_cache(sub_cache_key)
	if cacheOk and isinstance(cached_subs, list):
		return cached_subs
	raw_subs = []
	for path, extra_params in _vod_resource_targets(params, "/subtitle/video"):
		try:
			res = mhub_geil_get("subtitle", path, params=extra_params, timeout=5, retries=0)
			if isinstance(res, dict) and res.get("subtitles"):
				raw_subs = res.get("subtitles") or []
				break
		except Exception:
			log("get_subtitles %s fehlgeschlagen:\n%s" % (path, format_exc()))
	de_urls, en_urls = [], []
	seen = set()
	for sub in raw_subs:
		if not isinstance(sub, dict): continue
		sub_url = sub.get("url")
		if not isinstance(sub_url, str) or not sub_url.startswith(("http://", "https://")) or sub_url in seen:
			continue
		lang = str(sub.get("language") or "").lower()
		if lang.startswith(("de", "ger")):
			seen.add(sub_url)
			de_urls.append(sub_url)
		elif lang.startswith("en"):
			seen.add(sub_url)
			en_urls.append(sub_url)
	urls = (de_urls + en_urls)[:15]
	if urls:
		set_cache(sub_cache_key, urls, 6)
	return urls

def get_mirrors(params):
	"""Sortierte Mirrors des Titels mit deutscher Sprache, None wenn es keine gibt."""
	cache_params = dict(params)
	cache_params["site"] = "vavoo"
	cacheOk, mirrors = get_cache(cache_params)
	if not cacheOk:
		mirrors = []
		for path, extra_params in _vod_resource_targets(params, "/source/video"):
			res = mhub_geil_get("vod", path, params=extra_params, timeout=10, retries=1)
			mirrors = res.get("sources") if isinstance(res, dict) else (res if isinstance(res, list) else [])
			if mirrors:
				set_cache(cache_params, mirrors, 1)
				break
	if not mirrors: return None
	newurllist = []
	max_quali = int(getSetting("stream_quali") or 0)
	resolver_mode = getSetting("vod_resolver") or "0"
	for a in mirrors:
		if "de" not in (a.get("languages") or []): continue
		hoster = urlparse(a.get("url", "")).netloc
		if not hoster or "streamz" in hoster: continue # den hoster kann man vergessen
		can_mhub = vod_can_resolve(a.get("url", ""))
		if resolver_mode == "1" and not can_mhub: continue # ohne ResolveURL nicht aufloesbar
		raw_q = str(a.get("quality") or a.get("tag") or "SD").strip()
		q_upper = raw_q.upper()
		if q_upper in ("2160P", "4K", "UHD"):
			if max_quali > 0: continue
			mname, mweight = "%s 2160p" % hoster, 2160 + random.randint(0, 9)
		elif q_upper in ("1080P", "FHD"):
			if max_quali > 0: continue
			mname, mweight = "%s 1080p" % hoster, 1080 + random.randint(0, 9)
		elif q_upper in ("800P", "720P", "HD"):
			if max_quali > 1: continue
			q_label = "800p" if q_upper == "800P" else "720p"
			q_base = 800 if q_upper == "800P" else 720
			mname, mweight = "%s %s" % (hoster, q_label), q_base + random.randint(0, 9)
		else:
			mname, mweight = hoster, random.randint(0, 9)
		if can_mhub and resolver_mode != "2": mweight += 10 # APK-Resolver-Hoster innerhalb gleicher Qualitaet zuerst
		newurllist.append({"name": mname, "weight": mweight, "hoster": hoster, "url": a["url"]})
	if not newurllist: return None
	mirrors = list(sorted(newurllist, key=lambda x: x["weight"], reverse=True))
	for i, a in enumerate(mirrors, 1): a["name"] = "%s. %s" % (i, a["name"])
	return mirrors

def get(params):
	manual = True if params.get("manual") == "true" else False
	find = True if params.get("find") == "true" else False
	mirrors = get_mirrors(params)
	if not mirrors:
		log("Keine Mirrors gefunden")
		if not find: showFailedNotification()
		return
	else:
		streamurl = None
		log(mirrors)
		if getSetting("stream_select") == "0" or manual:
			index = dialog.select("VAVOO", [ mirror["name"] for mirror in mirrors ])
			if index == -1: return
			if getSetting("auto_try_next_stream") !="true": mirrors = [mirrors[index]]
			else: mirrors = mirrors[index:]
		chosen_mirror = None
		for mirror in mirrors:
			streamurl = checkstream(resolve(mirror)) if getSetting("stream_check") == "true" else resolve(mirror)
			if streamurl:
				chosen_mirror = mirror
				break
		if find and streamurl: return streamurl
		elif not streamurl:
			if find: return
			return showFailedNotification("Stream not resolvable or down")
		else:
			log("Spiele :%s" % streamurl)
			o = ListItem(getInfoLabel("ListItem.Title"))
			o.setProperty("IsPlayable", "true")
			is_hls = ".m3u8" in streamurl.lower() or (isinstance(chosen_mirror, dict) and chosen_mirror.get("resolved_format") == "hls")
			if is_hls:
				o.setProperty("inputstream", "inputstream.adaptive")
				o.setProperty('inputstream.adaptive.config', '{"ssl_verify_peer":false}')
				if "|" in streamurl:
					streamurl, headers = streamurl.split("|", 1)
					# ISA 21.5 kennt nur manifest_headers/stream_headers; ohne manifest_headers
					# laedt es die Playlist mit Kodi-User-Agent (filemoon-CDN antwortet dann 404)
					o.setProperty('inputstream.adaptive.manifest_headers', headers)
					o.setProperty('inputstream.adaptive.stream_headers', headers)
					o.setProperty('inputstream.adaptive.common_headers', headers)
			subs = []
			if isinstance(chosen_mirror, dict):
				hoster_de, hoster_en = [], []
				for sub in chosen_mirror.get("resolved_subtitles") or []:
					if not isinstance(sub, dict): continue
					sub_url = sub.get("url")
					if not isinstance(sub_url, str) or not sub_url.startswith(("http://", "https://")): continue
					lang = str(sub.get("language") or sub.get("lang") or "").lower()
					if lang.startswith(("de", "ger")): hoster_de.append(sub_url)
					elif lang.startswith("en"): hoster_en.append(sub_url)
				subs = hoster_de + hoster_en
			for sub_url in get_subtitles(params):
				if sub_url not in subs: subs.append(sub_url)
			if subs and hasattr(o, "setSubtitles"):
				o.setSubtitles(subs)
			o.setPath(streamurl)
			if int(sys.argv[1]) > 0: set_resolved(o)
			else:
				from vavoo.player import cPlayer
				player().play(streamurl, o)
				return cPlayer().startPlayer()
