# -*- coding: utf-8 -*-
"""Reads the user data of Skin Shortcuts 1.x/2.x from a folder or a ZIP file."""

import ast
import json
import os
import posixpath
import xml.etree.ElementTree as ET
import zipfile

DATA_SUFFIX = ".data.xml"
PROPERTIES_SUFFIX = ".properties"
MAX_FILE_SIZE = 8 * 1024 * 1024


class OldData:
    """Old menus by file name (without .DATA.xml) and properties by skin id."""

    def __init__(self, name, files):
        self.name = name
        self.menus = {}
        self.properties = {}
        self.errors = []
        self.shared = True
        for filename, raw in files.items():
            lower = filename.lower()
            try:
                if lower.endswith(DATA_SUFFIX):
                    root = ET.fromstring(raw)
                    self.menus[lower[:-len(DATA_SUFFIX)]] = root.findall("shortcut")
                elif lower.endswith(PROPERTIES_SUFFIX):
                    self.properties[filename[:-len(PROPERTIES_SUFFIX)]] = _properties(raw)
                elif lower == "settings.xml":
                    self.shared = _shared(raw)
            except (ET.ParseError, ValueError, SyntaxError, TypeError) as error:
                self.errors.append("%s: %s" % (filename, error))

    def skins(self):
        """Skins this data can belong to: from the properties and from unshared main menus."""
        found = set(self.properties)
        found.update(m[:-len("-mainmenu")] for m in self.menus if m.endswith("-mainmenu"))
        return sorted(found)

    def menu(self, slug, skin):
        """Shortcut nodes of a menu, None without a file; unshared menus carry the skin id."""
        own, common = "%s-%s" % (skin.lower(), slug), slug
        for key in ((common, own) if self.shared else (own, common)):
            if key in self.menus:
                return self.menus[key]
        return None


def _properties(raw):
    text = raw.decode("utf-8-sig")
    try:
        data = json.loads(text)
    except ValueError:
        data = ast.literal_eval(text)  # format of very old versions
    return [[str(v) if v is not None else "" for v in row[:4]]
            for row in data if isinstance(row, (list, tuple)) and len(row) >= 4]


def _shared(raw):
    for setting in ET.fromstring(raw).iter("setting"):
        if setting.get("id") == "shared_menu":
            return (setting.text or setting.get("value") or "true").strip().lower() != "false"
    return True


def _wanted(name):
    lower = name.lower()
    return lower.endswith((DATA_SUFFIX, PROPERTIES_SUFFIX)) or lower == "settings.xml"


def from_folder(path):
    """Old data of one folder, None without old menus."""
    files = {}
    if os.path.isdir(path):
        for name in os.listdir(path):
            full = os.path.join(path, name)
            if _wanted(name) and os.path.isfile(full) and os.path.getsize(full) <= MAX_FILE_SIZE:
                with open(full, "rb") as handle:
                    files[name] = handle.read()
    data = OldData(path, files)
    return data if data.menus else None


def search_folder(path):
    """Old data in the folder itself or below it, such as an unpacked build."""
    direct = from_folder(path)
    if direct:
        return [direct]
    found = []
    for root, _, names in os.walk(path):
        if os.path.basename(root) == "script.skinshortcuts" and \
                any(n.lower().endswith(DATA_SUFFIX) for n in names):
            data = from_folder(root)
            if data:
                found.append(data)
    return found


def from_zip(path):
    """Every set of old data in a ZIP file, one per profile."""
    folders = {}
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            folder, name = posixpath.split(info.filename.replace("\\", "/"))
            if _wanted(name) and info.file_size <= MAX_FILE_SIZE and \
                    (not folder or posixpath.basename(folder) == "script.skinshortcuts"):
                folders.setdefault(folder, []).append((name, info))
        sets = []
        for folder, entries in sorted(folders.items()):
            if any(name.lower().endswith(DATA_SUFFIX) for name, _ in entries):
                sets.append(OldData(folder or os.path.basename(path),
                                    {name: archive.read(info) for name, info in entries}))
    return [data for data in sets if data.menus]
