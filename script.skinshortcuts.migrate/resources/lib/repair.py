# -*- coding: utf-8 -*-
"""Repairs userdata of early version 3 betas. Runs without Kodi.

They stored a submenu under the name of its template or item ("movies"), shared by every item
that used it. Version 3 now expects one entry per item ("mainmenu/movies") and ignores the old
ones. Names that are still valid today, such as submenus no item links, are left alone.
"""

import copy


def _items(menu):
    return [i for i in menu.get("items") or [] if isinstance(i, dict) and i.get("name")]


def _owners(menus, skin):
    """Items of the main menus: (menu name, item name, linked submenu, label, own entry)."""
    for menu, defaults in skin.menus.items():
        diff = menus.get(menu) or {}
        entries = {i["name"]: i for i in _items(diff)}
        removed = diff.get("removed") or []
        for item in defaults:
            if item.name in removed:
                continue
            entry = entries.get(item.name, {})
            linked = entry.get("submenu")
            yield (menu, item.name, item.submenu if linked is None else linked,
                   entry.get("label") or item.label, entry)
        names = {item.name for item in defaults}
        for name, entry in entries.items():
            if entry.get("is_new") and name not in names:
                yield menu, name, entry.get("submenu") or "", entry.get("label") or name, entry


def repair(menus, skin):
    """Returns the repaired menus and what was moved as (item label, number of entries)."""
    menus = copy.deepcopy(menus)
    owners = list(_owners(menus, skin))
    linked = {i.submenu for defaults in skin.menus.values() for i in defaults}
    linked.update(i.get("submenu") for m in menus.values() for i in _items(m))
    custom = {value for m in menus.values() for i in _items(m)
              for key, value in (i.get("properties") or {}).items()
              if key.startswith("customWidget")}
    moved = []
    for key in list(menus):
        if "/" in key or key in skin.menus or key in custom or key.startswith("custom-"):
            continue
        template = key in skin.submenus
        if template and key not in linked:
            continue  # still read under this name
        old = menus[key]
        if not template:
            # without a template only complete items can be shown
            old = {"items": [i for i in _items(old) if i.get("is_new") or i.get("label")]}
        if not old.get("items") and not old.get("removed"):
            continue
        found = False
        for menu, name, submenu, label, entry in owners:
            by_name = not submenu and name == key and (not template or entry.get("is_new"))
            if submenu != key and not by_name:
                continue
            found = True
            target = "%s/%s" % (menu, name)
            if target in menus:
                continue  # changed since then, the newer state wins
            menus[target] = copy.deepcopy(old)
            if template and by_name:
                entry["submenu"] = key  # was found by its name before
            moved.append((label, len(old.get("items") or []) + len(old.get("removed") or [])))
        if found:
            del menus[key]
    return menus, moved
