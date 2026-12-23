# -*- coding: utf-8 -*-
from vavoo.utils import *

VAV_CACHE_TTL = 2 * 3600

def vavoo_groups():
	log("Getting VAVOO groups and md5")
	groups = []
	try:
		req = mhub_geil_get("live", "/catalog/live/channels.json", params={"sort": "name"}, timeout=10, retries=1)
		if isinstance(req, dict):
			for flt in req.get("features", {}).get("filter", []):
				if isinstance(flt, dict) and flt.get("id") == "group":
					groups = [v["id"] for v in flt.get("values", []) if isinstance(v, dict) and v.get("id")]
					break
			if not groups:
				seen = set()
				for item in req.get("items", []):
					for tag in (item.get("tags") or []):
						if tag and tag not in seen:
							seen.add(tag)
							groups.append(tag)
	except Exception:
		log(L(30721) % format_exc())
	if groups:
		groups = sorted(set(groups))
		set_cache("vav_groups", groups, 6)
	else:
		cacheOk, cached = get_cache("vav_groups")
		if cacheOk and isinstance(cached, list):
			groups = cached
	return groups, md5(json.dumps(groups).encode("utf-8")).hexdigest()

def _auto_vavoo_groups(all_groups=None):
	if all_groups is None:
		all_groups, _ = vavoo_groups()
	return [g for g in all_groups if is_german_language_group(g)]

def choose():
	groups, hash = vavoo_groups()
	cacheOk, b = get_cache("groups")
	oldgroups = [a for a in (b or []) if a in groups] if cacheOk and isinstance(b, list) else []
	if not oldgroups:
		oldgroups = _auto_vavoo_groups(groups)
	preselect = [groups.index(oldgroup) for oldgroup in oldgroups]
	indicies = selectDialog([ascii_group_title(g) for g in groups], L(30179), True, preselect)
	if not indicies:
		return []
	group = [groups[i] for i in indicies]
	set_cache("groups", group)
	return group

def new_vav_channels(group, signature=None):
	items = []
	cursor = None
	seen_cursors = set()
	while True:
		try:
			params = {"sort": "name", "filter[group]": group}
			if cursor not in (None, ""):
				params["cursor"] = cursor
			req = mhub_geil_get("live", "/catalog/live/channels.json", params=params, timeout=10, retries=1)
			if not isinstance(req, dict):
				break
			for r in req.get("items", []):
				if r.get("url") and r.get("name"):
					items.append({"url": r["url"], "name": r["name"], "group": group})
			next_cursor = req.get("nextCursor")
			if next_cursor in (None, "") or next_cursor in seen_cursors:
				break
			seen_cursors.add(next_cursor)
			cursor = next_cursor
		except Exception:
			log(format_exc())
			break
	return items

def get_vav_channels(groups=False):
	if groups == False:
		cacheOk, groups = get_cache("groups")
		if not cacheOk or not groups:
			groups = _auto_vavoo_groups()
			if groups:
				set_cache("groups", groups)
	if not groups:
		groups = choose()
	if not groups:
		return {}
	cacheOk, chan = get_cache("vav_channels")
	if cacheOk and isinstance(chan, dict) and chan.get("version") == 2 and isinstance(chan.get("by_group"), dict):
		by_group = dict(chan["by_group"])
	else:
		by_group = {}
	now = time.time()
	missing = [g for g in groups if g not in by_group or (now - by_group[g].get("ts", 0)) > VAV_CACHE_TTL]
	if missing:
		log("Getting new VAVOO Channels for %s" % missing)
		updated = False
		with ThreadPoolExecutor(max_workers=min(max(len(missing), 1), 4)) as executor:
			future_map = {executor.submit(new_vav_channels, g): g for g in missing}
			for future in as_completed(future_map):
				g = future_map[future]
				try:
					fetched_items = future.result() or []
				except Exception:
					log(format_exc())
					fetched_items = []
				if fetched_items:
					by_group[g] = {"ts": now, "items": fetched_items}
					updated = True
		if updated:
			set_cache("vav_channels", {"version": 2, "by_group": by_group})
	vavchannels = {}
	for group in groups:
		for item in by_group.get(group, {}).get("items", []):
			name = filterout(item["name"]).strip()
			if not name or not name.strip("])"): continue
			if name not in vavchannels: vavchannels[name] = []
			if item["url"] not in vavchannels[name]:
				vavchannels[name].append(item["url"])
	return vavchannels
