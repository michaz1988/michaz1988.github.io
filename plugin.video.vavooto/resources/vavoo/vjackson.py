# -*- coding: utf-8 -*-
from vavoo.utils import *

urllib3.disable_warnings()

# Genre-Name -> (TMDb-ID, Icon aus resources/art bzw. Skin); Icon fuer unbekannte Namen: DefaultGenre
_GENRES = {
	"Action": ("28", "Action"), "Abenteuer": ("12", "Adventure"), "Action & Adventure": ("10759", "Adventure"),
	"Animation": ("16", "Animation"), "Komödie": ("35", "Comedy"), "Krimi": ("80", "Crime"),
	"Dokumentarfilm": ("99", "Documentary"), "Drama": ("18", "Drama"), "Familie": ("10751", "Family"),
	"Kids": ("10762", "Children"), "Fantasy": ("14", "Fantasy"), "Historie": ("36", "History"), "Horror": ("27", "Horror"),
	"Musik": ("10402", "Music"), "Mystery": ("9648", "Mystery"), "News": ("10763", "News"), "Reality": ("10764", "Reality-TV"),
	"Liebesfilm": ("10749", "Romance"), "Science Fiction": ("878", "Sci-Fi"), "Sci-Fi & Fantasy": ("10765", "Sci-Fi"),
	"Soap": ("10766", "Sitcom"), "Talk": ("10767", "Biography"), "TV-Film": ("10770", "Mini-Series"), "Thriller": ("53", "Thriller"),
	"Kriegsfilm": ("10752", "War"), "War & Politics": ("10768", "War"), "Western": ("37", "Western"),
}
# Rueckfall, wenn das mhub-Manifest nicht erreichbar ist
_FALLBACK_GENRES = {
	"movie": ["Action", "Abenteuer", "Animation", "Komödie", "Krimi", "Dokumentarfilm", "Drama", "Familie", "Fantasy", "Historie",
		"Horror", "Musik", "Mystery", "Liebesfilm", "Science Fiction", "TV-Film", "Thriller", "Kriegsfilm", "Western"],
	"series": ["Action & Adventure", "Animation", "Komödie", "Krimi", "Dokumentarfilm", "Drama", "Familie", "Kids", "Mystery",
		"News", "Reality", "Sci-Fi & Fantasy", "Soap", "Talk", "War & Politics", "Western"],
}
_NOUN = {"series": "Serien", "movie": "Filme"}
# TMDb-Trends kennen keine Filter: mit Genre/Jahr/Sprache nur diese Sortierungen
_FILTER_SORTS = ("popularity", "releaseDate")
# Per Plugin-URL aufrufbare Funktionen (main.py ruft nur diese auf)
ACTIONS = frozenset(("menu", "indexMovie", "indexSerie", "live", "group_tv", "a_z_tv", "show", "search",
	"global_search", "global_results", "genres", "years", "person_search", "persons", "cast", "seasons", "episodes", "get"))

def menu(params):
	set_content("files")
	addDir2("Live", "DefaultAddonPVRClient", "live")
	addDir2("Filme", "DefaultMovies", "indexMovie")
	addDir2("Serien", "DefaultTVShows", "indexSerie")
	addDir2("Suche", "DefaultAddonsSearch", "global_search", id="global")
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
		gruppen = portal.genres(cached=True)
		for title, groupid in  (gruppen.items() if isinstance(gruppen, dict) else []):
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
	# Nur der Buchstabe kommt in die URL; die Sender filtert vjlive.channels beim Oeffnen.
	from vavoo import vjlive
	letters = sorted({vjlive.az_letter(name) for name in vjlive.getchannels()})
	for letter in letters:
		addDir2(letter, "DefaultAddonPVRClient", "channels", letter=letter)
	end()

def _safe_listitem(params):
	"""createListItem, das bei einem Fehler None liefert: ein kaputter Eintrag leert nicht die ganze Liste."""
	try:
		return createListItem(dict(params))
	except Exception:
		log("ListItem %s fehlgeschlagen:\n%s" % (params.get("id"), format_exc()))
		return None

def _catalog_kind(params):
	"""'series', 'movie' oder 'mixed' (Personen-Kataloge mischen Filme und Serien)."""
	vid = params["id"]
	if vid == "person":
		return "mixed"
	return "series" if vid.startswith("series") or vid == "tmdb.series" else "movie"

def _item_context(urlparams):
	"""Kontextmenue eines Titels: Empfohlen, Aehnlich, Besetzung (Kataloge von mhub.mx)."""
	vid, name = urlparams["id"], urlparams.get("n") or ""
	mtype, tmdb_id = vid.split(".", 1)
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
	noun = _NOUN.get(kind)
	cat = params.get("title") or params.get("genre") or ("Suchergebnisse" if params.get("search") else ("Beliebte %s" % noun if "popular" in params["id"] else "Angesagte %s" % noun))
	set_content({"series": "tvshows", "movie": "movies"}.get(kind, "videos"))
	set_category(cat)
	paramslist = [{"action": "get" if e["id"].startswith("movie") else "seasons", "id": e["id"], "n": e["name"]} for e in data]
	if extra_infos():
		# Vollstaendige TMDb-Daten: eine Abfrage pro Eintrag (gecacht).
		with ThreadPoolExecutor(max_workers=min(10, max(len(paramslist), 1))) as executor:
			futures = [executor.submit(_safe_listitem, urlparams) for urlparams in paramslist]
		items = [(urlparams, f.result()) for urlparams, f in zip(paramslist, futures)]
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
	_add_next(params, "show", next)
	end()

def catalog_list(params):
	kind = _catalog_kind(params)
	media_type = "series" if kind == "series" else "movie"
	qparams = {}
	# Empfohlen/Aehnlich/Person (params["catalog"]): fertige Kataloge ohne Sortierung und Filter
	catalog = params.get("catalog") or ("series" if kind == "series" else "movie")
	path = "/catalog/%s/%s.json" % ("series" if kind == "series" else "video", catalog)
	if params.get("search"):
		qparams["search"] = params["search"]
	elif not params.get("catalog"):
		if params.get("genre"):
			# Genre-ID; Namen stammen aus aelteren Favoriten/Links
			g = str(params["genre"])
			gid = g if g.isdigit() else _GENRES.get(g, (None,))[0]
			if gid:
				qparams["filter[genre]"] = gid
		if params.get("year"):
			qparams["filter[year]"] = str(params["year"])
		if params.get("lang"):
			qparams["filter[with_original_language]"] = str(params["lang"])
		sort = params.get("sort") or ("trendingDay" if "trending" in params["id"] else "popularity")
		# qparams enthaelt hier nur Filter
		qparams["sort"] = "popularity" if qparams and sort not in _FILTER_SORTS else sort
	cursor = _cursor(params)
	if cursor:
		qparams["cursor"] = cursor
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

def _cursor(params):
	cursor = params.get("cursor")
	return None if cursor in (None, "", "None") else str(cursor)

def _add_next(params, action, cursor):
	if cursor:
		addDir(">>> Weiter", dict(params, action=action, cursor=cursor))

def _search_history(params, heading, target_id, list_action, icon, run):
	"""Suchverlauf: ohne Verlauf (oder bei 'Neue Suche') Tastatur, sonst Liste der bisherigen Suchen."""
	key = search_cache_key(params["id"])
	cacheOk, history = get_cache(key)
	if not cacheOk or not isinstance(history, dict): history = {}
	if not history or params.get("newsearch"):
		kb = xbmc.Keyboard(list(history)[-1] if history else "", heading, False)
		kb.doModal()
		query = kb.getText().strip() if kb.isConfirmed() else ""
		if not query:
			return
		history.pop(query, None)
		history[query] = para = {"id": target_id, "search": query}
		set_cache(key, history, False)
		run(para)
	else:
		addDir2("Neue Suche", "DefaultAddonsSearch", params["action"], id=params["id"], newsearch=True)
		for query, search_params in history.items():
			cm = [("Suchverlauf löschen", "RunPlugin(%s?action=delete_search&id=%s)" % (sys.argv[0], params["id"])),
				("Suche löschen", "RunPlugin(%s?action=delete_search&id=%s&single=%s)" % (sys.argv[0], params["id"], quote_plus(query)))]
			if not isinstance(search_params, dict):
				search_params = {"id": search_params}
			addDir2(query, icon, list_action, context=cm, **search_params)
		end()

def search(params):
	kind = _catalog_kind(params)
	_search_history(dict(params, action="search"), "VAVOO.TO - %s SUCHE" % ("SERIEN" if kind == "series" else "FILM"),
		"tmdb.%s" % kind, "show", "DefaultAddonsSearch", show)

def global_search(params):
	_search_history(dict(params, action="global_search"), "VAVOO.TO - SUCHE", "global", "global_results", "DefaultAddonsSearch", global_results)

def global_results(params):
	"""Suche in Filmen, Serien und Personen (mhub.mx), parallel; je Bereich ein Ordner mit Trefferzahl."""
	query = params["search"]
	set_content("files")
	set_category("Suche: %s" % query)
	entries = (
		("Filme", "DefaultMovies", "show", {"id": "tmdb.movie", "search": query}),
		("Serien", "DefaultTVShows", "show", {"id": "tmdb.series", "search": query}),
		("Personen", "DefaultActor", "persons", {"id": "person", "search": query}),
	)
	with ThreadPoolExecutor(max_workers=len(entries)) as executor:
		futures = [executor.submit(person_list if action == "persons" else catalog_list, target) for _, _, action, target in entries]
	found = False
	for (label, icon, action, target), f in zip(entries, futures):
		try:
			res = f.result()
		except Exception:
			log("Suche %s fehlgeschlagen:\n%s" % (label, format_exc()))
			continue
		if not res["data"]:
			continue
		found = True
		count = "%s+" % len(res["data"]) if res.get("next") else len(res["data"])
		addDir2("%s (%s)" % (label, count), icon, action, **target)
	if not found:
		showFailedNotification("Keine Treffer für %s" % query)
		return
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
		# auch ein Fehlschlag wird (kurz) gecacht, damit nicht jedes Oeffnen auf den Timeout wartet
		set_cache("mhub_tmdb_filters", filters, 24 if filters else 1)
	values = (filters.get(kind) or {}).get(filter_id) or []
	return [v for v in values if isinstance(v, dict) and v.get("id") and v.get("name")]

def genres(params):
	kind = _catalog_kind(params)
	values = _catalog_filter_values(kind, "genre")
	if not values:
		values = [{"id": _GENRES[n][0], "name": n} for n in _FALLBACK_GENRES[kind]]
	for v in values:
		addDir2(v["name"], _GENRES.get(v["name"], (None, "DefaultGenre"))[1], "show", id=params["id"], genre=str(v["id"]), title=v["name"])
	end()

def years(params):
	kind = _catalog_kind(params)
	values = [str(v["id"]) for v in _catalog_filter_values(kind, "year") if str(v["id"]).isdigit()]
	if not values:
		values = [str(y) for y in range(time.localtime().tm_year, 1899, -1)]
	icon = getIcon("DefaultYear")
	for year in values:
		addDir(year, {"action": "show", "id": params["id"], "year": year, "title": "%s %s" % (_NOUN[kind], year)}, icon)
	end()

def person_search(params):
	_search_history(dict(params, action="person_search"), "VAVOO.TO - PERSONENSUCHE", "person", "persons", "DefaultActor", persons)

def _person_dir(meta, name, image, catalog_id, label=None, plot=None):
	"""Ordner fuer eine Person: oeffnet ihre Filme und Serien (mhub-Katalog person_<id>)."""
	image = meta._img(image, "w185") or "DefaultActor.png"
	o = meta._apply(ListItem(label or name), {"title": name, "plot": plot or " "}, {"icon": image, "thumb": image, "poster": image})
	add({"action": "show", "id": "person", "catalog": catalog_id, "title": name}, o, True)

def person_list(params):
	"""Personensuche bei mhub.mx: Personen mit eigenem Katalog, ohne Doppelte."""
	qparams = {"search": params["search"]}
	if _cursor(params):
		qparams["cursor"] = _cursor(params)
	res = mhub_tmdb_get("/catalog/page/person.json", params=qparams, timeout=10, retries=1) or {}
	data, seen = [], set()
	for p in res.get("items") or []:
		catalog_id = (p.get("directory") or {}).get("catalogId")
		if catalog_id and catalog_id not in seen and p.get("name"):
			seen.add(catalog_id)
			data.append(dict(p, catalogId=catalog_id))
	return {"data": data, "next": res.get("nextCursor")}

def persons(params):
	set_content("videos")
	set_category("Personen: %s" % params.get("search", ""))
	from vavoo import meta
	res = person_list(params)
	for p in res["data"]:
		_person_dir(meta, p["name"], (p.get("images") or {}).get("poster"), p["catalogId"])
	_add_next(params, "persons", res["next"])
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
		_person_dir(meta, p["name"], p["image"], catalog_id, label=label, plot=roles)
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
	_episodes = meta.season_episodes(params["id"], season, item)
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
	data = get_meta(params)
	_seasons = data["seasons"] if data else []
	if not _seasons:
		showFailedNotification("Keine Staffeln gefunden")
		return
	if len(_seasons) == 1:
		params["s"] = str(_seasons[0]["season_number"])
		return _episodes_tmdb(params)
	params["action"] = "episodes"
	for season in _seasons:
		params["s"] = str(season["season_number"])
		o = _safe_listitem(params)
		if o: add(params, o, True)
	end()

def _episodes_tmdb(params):
	set_content("episodes")
	set_category("Staffel %s/Episoden" %params["s"])
	data = get_meta(params)
	count = data["infos"].get("sortepisode") or 0 if data else 0
	if not count:
		showFailedNotification("Keine Episoden gefunden")
		return
	params["action"] = "get"
	paramslist = [dict(params, e=str(i)) for i in range(1, count + 1)]
	# parallel wie in show(); die Staffeldaten liegen nach dem ersten Abruf im Cache
	with ThreadPoolExecutor(max_workers=min(10, count)) as executor:
		futures = [executor.submit(_safe_listitem, p) for p in paramslist]
	for p, f in zip(paramslist, futures):
		o = f.result()
		if not o: continue
		o.addContextMenuItems([("Manuelle Stream Auswahl", "RunPlugin(%s&manual=true)" % url_for(p))])
		add(p, o)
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
	if mode == "2" or _is_doodstream(_mirror_url(mirror)):
		# Doodstream: mhub liefert dafuer teils einen Umweg ueber einen Server,
		# dessen Playlist antwortet, die Segmente aber nicht; ResolveURL ist dort verlaesslicher.
		return resolveurl() or mhub()
	return mhub() or resolveurl()

_DOOD_HOSTS = ("dood", "d0o0d", "d000d", "d0000d", "ds2play", "ds2video", "dooood", "vide0", "do7go", "all3do")

def _is_doodstream(url):
	host = urlparse(url or "").netloc.lower()
	return any(h in host for h in _DOOD_HOSTS)

_HLS_MAX_PLAYLIST = 512 * 1024

def _read_playlist(res):
	"""HLS-Playlist begrenzt einlesen."""
	data = b""
	for chunk in res.iter_content(16384):
		data += chunk
		if len(data) >= _HLS_MAX_PLAYLIST: break
	return data.decode("utf-8", "ignore")

def _first_hls_uri(text, base):
	"""Erste Variante (Master-Playlist) bzw. erstes Segment (Media-Playlist) als absolute URL."""
	lines = [l.strip() for l in text.splitlines()]
	is_master = any(l.startswith("#EXT-X-STREAM-INF") for l in lines)
	for l in lines:
		if l and not l.startswith("#"):
			return urljoin(base, l), is_master
	return None, is_master

def _check_hls_segment(url, text, headers):
	"""Laedt das erste Segment an: Playlists, deren Segmente nicht kommen, fallen so sofort durch."""
	for _ in range(3): # Master -> Media -> Segment
		uri, is_master = _first_hls_uri(text, url)
		if not uri:
			raise Exception("HLS-Playlist ohne Eintraege")
		res = request("GET", uri, headers=headers, stream=True, timeout=(4, 6), retries=0, verify=False)
		try:
			res.raise_for_status()
			if is_master:
				url, text = uri, _read_playlist(res)
				if "#EXTM3U" not in text[:512]:
					raise Exception("Ungueltige HLS-Unterplaylist")
				continue
			chunk = next(res.iter_content(2048), b"")
			if not chunk:
				raise Exception("Leeres HLS-Segment")
			if chunk.lstrip()[:15].lower().startswith((b"<!doctype", b"<html", b"<head", b"<body")):
				raise Exception("HTML statt HLS-Segment")
			return
		finally:
			res.close()
	raise Exception("HLS-Playlists zu tief verschachtelt")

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
			text = chunk.decode("utf-8", "ignore")
			if len(chunk) >= 2048: text += _read_playlist(res)
			_check_hls_segment(res.url or newurl, text, headers)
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
		if not find:
			resolve_failed()
			showFailedNotification()
		return
	else:
		streamurl = None
		log(mirrors)
		# Untertitel parallel zum Aufloesen holen (bis zu 2 x 5 s Zeitlimit)
		sub_pool = ThreadPoolExecutor(max_workers=1)
		sub_future = None if find else sub_pool.submit(get_subtitles, params)
		sub_pool.shutdown(wait=False)
		if getSetting("stream_select") == "0" or manual:
			index = dialog.select("VAVOO", [ mirror["name"] for mirror in mirrors ])
			if index == -1:
				resolve_failed()
				return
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
			resolve_failed()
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
			try: extra_subs = sub_future.result() if sub_future else []
			except Exception:
				log("get_subtitles fehlgeschlagen:\n%s" % format_exc())
				extra_subs = []
			for sub_url in extra_subs:
				if sub_url not in subs: subs.append(sub_url)
			if subs and hasattr(o, "setSubtitles"):
				o.setSubtitles(subs)
			o.setPath(streamurl)
			if int(sys.argv[1]) > 0: set_resolved(o)
			else:
				from vavoo.player import cPlayer
				player().play(streamurl, o)
				return cPlayer().startPlayer()
