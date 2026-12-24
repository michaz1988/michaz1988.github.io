# -*- coding: utf-8 -*-
"""Converts old Skin Shortcuts data to the userdata of version 3. Runs without Kodi."""

import hashlib
import re
import unicodedata

try:
    from unidecode import unidecode
except ImportError:
    def unidecode(text):
        decomposed = unicodedata.normalize("NFKD", text.replace("ß", "ss"))
        return "".join(c for c in decomposed if not unicodedata.combining(c))

# version 2 used these names instead of the string id
NICE_NAMES = {
    "3": "videos", "2": "music", "342": "movies", "20343": "tvshows", "32022": "livetv",
    "20389": "musicvideos", "10002": "pictures", "12600": "weather", "10001": "programs",
    "32032": "dvd", "10004": "settings", "32087": "radio",
}
# strings of the old script that version 3 no longer has, as Kodi strings
SCRIPT_STRINGS = {
    "32017": "19020", "32022": "19020", "32023": "19040", "32087": "19021", "32014": "3",
    "32015": "342", "32016": "20343", "32018": "20389", "32019": "2", "32020": "1",
    "32021": "10001", "32123": "15016",
}
SCRIPT_TEXTS = {
    "32032": "DVD", "32033": "Eject", "32046": "Update video library",
    "32047": "Update audio library", "32055": "Clean video library",
    "32056": "Clean audio library",
}
WINDOWS = {
    "10040": "addonbrowser", "10025": "videos", "videolibrary": "videos", "10502": "music",
    "musiclibrary": "music", "10002": "pictures", "10001": "programs", "10003": "filemanager",
    "10004": "settings", "favourites": "favouritesbrowser", "10134": "favouritesbrowser",
}
# renamed properties: old name -> possible new names
RENAMED = {
    "widgeticon": ("widgetArt",),
    "widgetsortdirection": ("widgetSort", "widgetSortOrder"),
}
# old property values whose meaning is only recognisable by the label
VALUE_LABELS = {
    "date": "552", "sorttitle": "551", "rating": "563", "lastplayed": "568",
    "lastused": "12012", "year": "562", "ascending": "584", "descending": "585",
}
DEFAULT_ICONS = {"", "defaultshortcut.png", "defaultfolder.png"}
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tbn")
RELOAD = re.compile(r"([?&]reload=\$INFO\[[^\]]*\])((?:&reload=\$INFO\[[^\]]*\])+)", re.I)


def slugify(text):
    """File name version 2 gave a menu."""
    text = unicodedata.normalize("NFKD", unidecode(text)).lower().replace("'", "")
    return re.sub(r"-{2,}", "-", re.sub(r"[^-a-z0-9]+", "-", text)).strip("-")


def plain(text):
    """Letters and digits only, for comparisons."""
    return re.sub(r"[\W_]+", "", (text or "").casefold())


def string_id(label):
    """The string id a label stands for, empty for plain text."""
    label = (label or "").strip()
    match = re.fullmatch(r"(?:::SCRIPT::|::LOCAL::)?(\d+)"
                         r"|\$LOCALIZE\[(\d+)\]"
                         r"|\$ADDON\[script\.skinshortcuts (\d+)\]"
                         r"|\$SKIN\[(\d+)\|.*\]", label, re.S)
    return next((g for g in match.groups() if g), "") if match else ""


def clean_path(path):
    """Drop the repeated reload parameter old versions kept appending."""
    return RELOAD.sub(lambda m: m.group(1), (path or "").strip())


def path_key(path):
    """Comparable form of a content path."""
    path = clean_path(path).strip('"').strip()
    base, _, query = path.partition("?")
    params = {p for p in query.split("&") if p and not p.lower().startswith("reload=")}
    return base.rstrip("/").lower(), frozenset(params)


def action_key(action):
    """Comparable form of an action: same window, same content."""
    action = clean_path(action)
    match = re.fullmatch(r"(?i)activatewindow\(\s*([^,)]+)\s*(?:,(.*))?\)", action, re.S)
    if not match:
        return re.sub(r'[\s"]+', "", action).lower().replace("()", "")
    window = match.group(1).strip().strip('"').lower()
    rest = re.sub(r"(?i),\s*return\s*$", "", match.group(2) or "")
    if rest.strip().lower() == "return":
        rest = ""
    return WINDOWS.get(window, window), path_key(rest)


def saved_text(label):
    """The translation a $SKIN label carries; its number belongs to the old skin version."""
    match = re.fullmatch(r"\$SKIN\[\d+\|[^|]*\|(.*)\]", (label or "").strip(), re.S)
    return match.group(1) if match and match.group(1) != "None" else ""


class Report:
    """What was transferred, for the summary."""

    def __init__(self):
        self.menus = []      # (menu name, number of items)
        self.widgets = []    # (item label, widget label, "skin" | "path" | "custom")
        self.problems = []   # (code, item label, detail)


class Converter:
    """Builds version 3 userdata from OldData and a SkinConfig."""

    def __init__(self, old, skin, source_skin, localize=None, has_image=None, kodi_version=21):
        self.old = old
        self.skin = skin
        self.source_skin = source_skin
        self.localize = localize or (lambda number: "")
        self.has_image = has_image or (lambda path: True)
        self.kodi_version = kodi_version
        self.report = Report()
        self.menus = {}
        self.used_slugs = set()
        self.properties = {}
        for group, label_id, name, value in old.properties.get(source_skin, []):
            self.properties.setdefault((group, label_id), {})[name] = value
        self.has_properties = source_skin in old.properties

    # --- labels ---------------------------------------------------------------------------

    def text(self, label):
        """The label as shown on screen."""
        if saved_text(label):
            return saved_text(label)
        number = string_id(label)
        if not number:
            return label or ""
        return self.localize(int(SCRIPT_STRINGS.get(number, number))) or \
            SCRIPT_TEXTS.get(number, "") or label

    def new_label(self, label):
        """The label in version 3 notation."""
        label = (label or "").strip()
        if saved_text(label):
            return saved_text(label)
        number = string_id(label)
        if not number:
            return label
        if number in SCRIPT_TEXTS:
            return SCRIPT_TEXTS[number]
        return "$LOCALIZE[%s]" % SCRIPT_STRINGS.get(number, number)

    def same_label(self, first, second):
        one, two = string_id(first), string_id(second)
        if one and one == two and not saved_text(first) and not saved_text(second):
            return True
        first, second = plain(self.text(first)), plain(self.text(second))
        return bool(first) and first == second

    # --- reading the old menu -------------------------------------------------------------

    def _old_items(self, group, nodes):
        """The old items with their label id, exactly as version 2 numbered them."""
        items, taken = [], set()
        for node in nodes:
            version = (node.findtext("version") or "").strip()
            if version.isdigit() and int(version) < 14 and int(version) != self.kodi_version:
                continue
            label = (node.findtext("label") or "").strip()
            actions = [(clean_path(a.text), (a.get("condition") or "").strip())
                       for a in node.findall("action") if (a.text or "").strip()]
            first = actions[0][0] if actions else "noop"
            base = label_id = self._label_id(label, first)
            count = 0
            while label_id in taken:
                label_id = "%s--%d" % (base, count)
                count += 1
            taken.add(label_id)
            props = dict(self.properties.get((group, label_id), {}))
            items.append({
                "label": label,
                "label_id": label_id,
                "default_id": (node.findtext("defaultID") or "").strip(),
                "actions": actions or [("noop", "")],
                "icon": props.pop("icon", "") or (node.findtext("icon") or "").strip(),
                "thumb": self._thumb(props.pop("thumb", ""), node),
                "visible": (node.findtext("visible") or "").strip(),
                "disabled": node.find("disabled") is not None,
                "properties": props,
            })
        return items

    @staticmethod
    def _thumb(value, node):
        # version 2 sometimes stored the word "thumb" instead of the picture
        return value if value and value != "thumb" else (node.findtext("thumb") or "").strip()

    @staticmethod
    def _label_id(label, action):
        if action.startswith("RunAddOn(") and "," not in action:
            return action[9:-1]
        if action.startswith("RunScript(") and "," not in action:
            return action[10:-1]
        if "plugin://" in action and "?" not in action:
            parts = action[15:-1].split(",")
            if len(parts) > 1:
                return parts[1].replace('"', "")[9:]
        slug = slugify((string_id(label) or label).replace(" ", "").lower())
        return NICE_NAMES.get(slug, slug)

    # --- menus ----------------------------------------------------------------------------

    def run(self):
        """Convert everything and return the "menus" part of the userdata."""
        for name in self.skin.menus:
            nodes = self._nodes(name)
            if nodes is None:
                continue
            defaults = self.skin.menus[name]
            old_items = self._old_items(name, nodes)
            pairs = self._convert_menu(name, old_items, defaults, "user")
            self._convert_submenus(name, pairs)
            self._convert_widgets(name, pairs)
        for slug in sorted(self._unused()):
            self.report.problems.append(("unused_menu", slug, ""))
        for error in self.old.errors:
            self.report.problems.append(("unreadable", error, ""))
        return self.menus

    def _nodes(self, group):
        slug = slugify(group)
        nodes = self.old.menu(slug, self.source_skin)
        if nodes is not None:
            self.used_slugs.add(slug)
        return nodes

    def _unused(self):
        prefix = self.source_skin.lower() + "-"
        others = tuple(s.lower() + "-" for s in self.old.skins() if s != self.source_skin)
        for key, nodes in self.old.menus.items():
            if not nodes or (others and key.startswith(others)):
                continue
            slug = key[len(prefix):] if key.startswith(prefix) else key
            if slug not in self.used_slugs:
                yield slug

    def _match(self, old_items, defaults):
        """Pair old items with the skin's items: action, id, content, then label."""
        def by_action(old, new):
            return {action_key(a) for a, _ in old["actions"]} == \
                {action_key(a) for a, _ in new.actions}

        def by_content(old, new):
            # same plugin listing, the old action only has more parameters
            one, two = (action_key(entry[0][0]) if entry else "" for entry in
                        (old["actions"], new.actions))
            return isinstance(one, tuple) and isinstance(two, tuple) and one[0] == two[0] and \
                one[1][0] == two[1][0] and bool(two[1][1]) and two[1][1] < one[1][1]

        def by_id(old, new):
            return bool(plain(old["default_id"])) and plain(old["default_id"]) == plain(new.name)

        def by_label(old, new):
            return self.same_label(old["label"], new.label)

        found, free = {}, list(defaults)
        for test in (by_action, by_id, by_content, by_label):
            for index, old in enumerate(old_items):
                if index in found:
                    continue
                match = next((new for new in free if test(old, new)), None)
                if match is not None:
                    found[index] = match
                    free.remove(match)
        return found, free

    def _convert_menu(self, key, old_items, defaults, prefix):
        """Store a menu's changes; returns (old item, default item, stored entry) per item."""
        found, free = self._match(old_items, defaults)
        entries, result = [], []
        for index, old in enumerate(old_items):
            default = found.get(index)
            entry = self._entry(old, default, key, index, prefix)
            entry["position"] = index
            entries.append(entry)
            result.append((old, default, entry))
        # items the old menu did not have stay available in the dialog, but switched off
        for offset, default in enumerate(free, start=len(old_items)):
            entries.append({"name": default.name, "disabled": True, "position": offset})
        if entries:
            self.menus[key] = {"items": entries}
            self.report.menus.append((key, len(old_items)))
        return result

    def _entry(self, old, default, key, index, prefix):
        actions = [{"action": a, "condition": c} if c else {"action": a}
                   for a, c in old["actions"]]
        icon = self._icon(old)
        if default is None:
            entry = {
                "name": self._unique(prefix, key, index, old["label"]),
                "label": self.new_label(old["label"]) or "-",
                "actions": actions,
                "icon": icon or "DefaultShortcut.png",
                "is_new": True,
            }
            if old["visible"]:
                entry["visible"] = old["visible"]
        else:
            entry = {"name": default.name}
            if old["label"] and not self.same_label(old["label"], default.label):
                entry["label"] = self.new_label(old["label"])
            if {action_key(a) for a, _ in old["actions"]} != \
                    {action_key(a) for a, _ in default.actions}:
                entry["actions"] = actions
            if icon and icon.lower() not in DEFAULT_ICONS and \
                    icon not in (default.icon, default.thumb):
                entry["icon"] = icon
            if old["visible"] and old["visible"] != default.visible:
                entry["visible"] = old["visible"]
        if old["disabled"]:
            entry["disabled"] = True
        return entry

    @staticmethod
    def _unique(prefix, *parts):
        digest = hashlib.md5("|".join(map(str, parts)).encode("utf-8")).hexdigest()
        return "%s-%s" % (prefix, digest[:8])

    def _icon(self, old):
        for value in (old["thumb"], old["icon"]):
            if not value:
                continue
            if value.startswith("$") or self.has_image(value):
                return value
            if value.lower().startswith("special://skin/"):
                # pictures that moved into the skin's Textures.xbt
                packed = value[len("special://skin/"):]
                packed = packed[len("media/"):] if packed.startswith("media/") else packed
                if self.has_image(packed):
                    return packed
        if old["thumb"] or old["icon"].lower() not in DEFAULT_ICONS:
            self.report.problems.append(
                ("missing_icon", self.text(old["label"]), old["thumb"] or old["icon"]))
        return ""

    def _convert_submenus(self, menu, pairs):
        for old, default, entry in pairs:
            nodes = self._nodes(old["label_id"])
            if nodes is not None:
                template = self.skin.submenus.get(default.submenu, []) if default else []
                key = "%s/%s" % (menu, entry["name"])
                items = self._old_items(old["label_id"], nodes)
                sub_pairs = self._convert_menu(key, items, template, "sub")
                self._convert_widgets(key, sub_pairs)
            self._convert_levels(old, entry)

    def _convert_levels(self, old, entry):
        """Additional menus per item ("movies.1"), where the skin still opens them."""
        for level in range(1, 6):
            group = "%s.%d" % (old["label_id"], level)
            nodes = self._nodes(group)
            if not nodes:
                continue
            if "{item}.%d" % level not in self.skin.item_menus:
                self.report.problems.append(("unused_menu", group, ""))
                continue
            key = "%s.%d" % (entry["name"], level)
            pairs = self._convert_menu(key, self._old_items(group, nodes), [], "sub")
            self._convert_widgets(key, pairs)

    # --- widgets, backgrounds and other properties ----------------------------------------

    def _convert_widgets(self, menu, pairs):
        for old, default, entry in pairs:
            props = dict(old["properties"])
            result = {}
            slots = {""} | {m.group(1) for m in
                            (re.fullmatch(r"widget(?:Path)?(\.\d+)", k) for k in props) if m}
            for slot in sorted(slots):
                result.update(self._widget(menu, old, default, entry, props, slot))
            result.update(self._background(old, props))
            result.update(self._other_properties(old, props))
            if result:
                entry["properties"] = result

    def _widget(self, menu, old, default, entry, props, slot):
        def take(name):
            return clean_path(props.pop("%s%s" % (name, slot), ""))

        name, label, path = take("widget"), take("widgetName"), take("widgetPath")
        kind, target = take("widgetType"), take("widgetTarget")
        has_default = default is not None and (
            default.widget if not slot else default.properties.get("widget" + slot))
        if not name and not path:
            # the user had no widget here, so the skin must not add its default
            return {"widget" + slot: ""} if has_default and self.has_properties else {}

        title = self.text(old["label"])
        shown = self.text(label) or name
        if "skinshortcuts-submenu" in path or "skinshortcuts-group-" in path:
            return self._submenu_widget(menu, old, default, entry, slot, shown)

        known = self._known_widget(name, path, kind)
        if known:
            result = {"widget" + slot: known["name"]}
            if label and not self.same_label(label, known["label"]):
                result["widgetLabel" + slot] = self.new_label(label)
            self.report.widgets.append((title, shown, "skin"))
            return result
        if not path or path.startswith("$INCLUDE["):
            self.report.problems.append(("widget", title, shown))
            return {"widget" + slot: ""} if has_default else {}

        source, fallback_type, fallback_target = self._path_kind(path)
        result = {
            "widget" + slot: self._unique("migrated", path),
            "widgetLabel" + slot: self.new_label(label) or shown,
            "widgetPath" + slot: path,
            "widgetType" + slot: {"video": "videos"}.get(kind, kind) or fallback_type,
            "widgetTarget" + slot: {"video": "videos"}.get(target, target) or fallback_target,
            "widgetSource" + slot: source,
        }
        self.report.widgets.append((title, shown, "path"))
        return result

    def _known_widget(self, name, path, kind):
        """The skin's widget with the same content, or with the same name if it has no path."""
        if path:
            wanted = path_key(path)
            same = [w for w in self.skin.widgets if w["path"] and path_key(w["path"]) == wanted]
            return next((w for w in same if w["type"] == kind), same[0] if same else None)
        own = [w for w in self.skin.widgets if not w["path"] or w["path"].startswith("$INCLUDE[")]
        return next((w for w in own if plain(w["name"]) == plain(name)), None) or \
            next((w for w in own if w["name"].startswith(name + "-")), None)

    @staticmethod
    def _path_kind(path):
        """Source, type and target for a widget path without these details."""
        lower = path.lower()
        if lower.endswith((".xsp", ".m3u", ".m3u8", ".pls")) or "playlists/" in lower:
            music = "/music/" in lower or "musicplaylists" in lower
            return "playlist", "songs" if music else "videos", "music" if music else "videos"
        for prefix, result in (
            ("plugin://plugin.audio.", ("addon", "songs", "music")),
            ("plugin://plugin.image.", ("addon", "pictures", "pictures")),
            ("plugin://plugin.program.", ("addon", "addons", "programs")),
            ("plugin://script.", ("addon", "videos", "videos")),
            ("plugin://", ("addon", "videos", "videos")),
            ("addons://", ("addon", "addons", "programs")),
            ("androidapp://", ("addon", "addon", "programs")),
            ("pvr://", ("pvr", "pvr", "pvr")),
            ("favourites://", ("favourites", "favourite", "videos")),
            ("musicdb://", ("library", "albums", "music")),
            ("library://music", ("library", "albums", "music")),
        ):
            if lower.startswith(prefix):
                return result
        return "library", "videos", "videos"

    def _submenu_widget(self, menu, old, default, entry, slot, shown):
        """ "My submenu" as widget: a widget of its own with the items of the submenu."""
        title = self.text(old["label"])
        custom = self.skin.custom_widget()
        key = "%s/%s" % (menu, entry["name"])
        items = [dict(i) for i in self.menus.get(key, {}).get("items", []) if not i.get("disabled")]
        template = {i.name: i for i in self.skin.submenus.get(default.submenu, [])} \
            if default else {}
        if key not in self.menus:
            items = [{"name": name} for name in template]
        if custom is None or not items:
            self.report.problems.append(("widget", title, shown))
            return {"widget" + slot: ""}

        target = self._unique("custom", key, slot)
        copies = []
        for index, item in enumerate(items):
            source = template.get(item["name"])
            copy = {
                "name": self._unique("sub", target, index),
                "label": item.get("label") or (self.new_label(source.label) if source else "-"),
                "actions": item.get("actions") or [
                    {"action": a, "condition": c} if c else {"action": a}
                    for a, c in (source.actions if source else [("noop", "")])],
                "icon": item.get("icon") or (source and (source.thumb or source.icon)) or
                        "DefaultShortcut.png",
                "position": index,
                "is_new": True,
            }
            visible = item.get("visible") or (source.visible if source else "")
            if visible:
                copy["visible"] = visible
            copies.append(copy)
        self.menus[target] = {"items": copies}
        self.report.widgets.append((title, shown, "custom"))
        result = {"widget" + slot: custom["name"], "customWidget" + slot: target}
        if shown and not self.same_label(shown, custom["label"]):
            result["widgetLabel" + slot] = shown
        return result

    def _background(self, old, props):
        value = props.pop("background", "")
        label = props.pop("backgroundName", "")
        playlist = props.pop("backgroundPlaylist", "")
        playlist_name = props.pop("backgroundPlaylistName", "")
        if not value and not playlist:
            return {}

        def of_type(*kinds):
            return next((b for b in self.skin.backgrounds if b["type"] in kinds), None)

        title = self.text(old["label"])
        if playlist:
            found = of_type("playlist", "live-playlist")
            if found:
                return {"background": found["name"], "backgroundPath": playlist,
                        "backgroundLabel": self.text(playlist_name) or self.text(found["label"]),
                        "backgroundType": found["type"]}
        found = next((b for b in self.skin.backgrounds if plain(b["name"]) == plain(value)), None) \
            or next((b for b in self.skin.backgrounds
                     if b["path"] and path_key(b["path"]) == path_key(value)), None)
        if found:
            return {"background": found["name"]}
        if "/" in value or "\\" in value:
            image = value.lower().split("|")[0].rstrip("/").endswith(IMAGE_TYPES)
            found = of_type("browse") if image else of_type("multi")
            if found:
                return {"background": value, "backgroundPath": value,
                        "backgroundLabel": self.text(label) or value,
                        "backgroundType": found["type"]}
        self.report.problems.append(("background", title, self.text(label) or value))
        return {}

    def _other_properties(self, old, props):
        """Layout, sorting, limit and other choices, where the skin still offers them."""
        result = {}
        known = {name.lower(): name for name in self.skin.properties}
        for key, value in props.items():
            base, dot, slot = key.partition(".")
            if not value or base in ("translatedPath", "customWidget") or \
                    (base.endswith("Name") and base[:-4] in props):
                continue
            names = (base,) + RENAMED.get(base.lower(), ())
            name = next((known[n.lower()] for n in names if n.lower() in known), "")
            new_value = self._option(name, value) if name else ""
            if new_value:
                result[name + dot + slot] = new_value
            else:
                self.report.problems.append(
                    ("property", self.text(old["label"]), "%s = %s" % (key, self.text(value))))
        return result

    def _option(self, name, value):
        options = self.skin.properties[name]
        if not options:
            return value
        for option, _ in options:
            if option.lower() == value.lower():
                return option
        wanted = VALUE_LABELS.get(value.lower(), value)
        for option, label in options:
            if self.same_label(wanted, label):
                return option
        number = re.fullmatch(r"(?:\$NUMBER\[)?(\d+)\]?", value)
        if number and "limit" in name.lower():
            return "$NUMBER[%s]" % number.group(1)
        return ""
