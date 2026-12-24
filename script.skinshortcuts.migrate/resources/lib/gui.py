# -*- coding: utf-8 -*-
"""Dialogs: choose the source, show what will be transferred, save, restore."""

import json
import os
import time
import traceback
import zipfile

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import source
from .convert import Converter, string_id
from .repair import repair
from .skin import SkinConfig

ADDON = xbmcaddon.Addon()
NAME = ADDON.getAddonInfo("name")
DATA_DIR = "special://profile/addon_data/script.skinshortcuts/"
BACKUPS_KEPT = 5


def tr(number):
    return ADDON.getLocalizedString(number)


def log(message, level=xbmc.LOGINFO):
    xbmc.log("[%s] %s" % (ADDON.getAddonInfo("id"), message), level)


def has_image(path):
    if path.startswith(("image://", "http://", "https://", "resource://")):
        return True
    if "://" in path or path.startswith("/") or path[1:3] == ":\\":
        return bool(xbmcvfs.exists(path))
    return bool(xbmc.skinHasImage(path))


def main():
    dialog = xbmcgui.Dialog()
    skin_id = xbmc.getSkinDir()
    shortcuts = xbmcvfs.translatePath("special://skin/shortcuts/")
    if not os.path.isfile(os.path.join(shortcuts, "menus.xml")):
        dialog.ok(NAME, tr(30010) % skin_id)
        return
    target = os.path.join(xbmcvfs.translatePath(DATA_DIR), "%s.userdata.json" % skin_id)
    try:
        installed = source.from_folder(xbmcvfs.translatePath(DATA_DIR))
        choices = []
        if installed:
            choices.append((tr(30001), lambda: [installed]))
        choices.append((tr(30002), _pick_zip))
        choices.append((tr(30003), _pick_folder))
        for path, label in ((target, tr(30005)), (_shortcuts_backup(target), tr(30006))):
            fixed = _repairable(path, shortcuts)
            if fixed:
                choices.append((label, lambda path=path, fixed=fixed:
                                _repair(path, target, *fixed)))
        if _backups(target):
            choices.append((tr(30004), lambda: _restore(target)))
        picked = dialog.select(NAME, [label for label, _ in choices])
        if picked < 0:
            return
        found = choices[picked][1]()
        if found is None:
            return
        if not found:
            dialog.ok(NAME, tr(30011))
            return
        _migrate(found, skin_id, shortcuts, target)
    except Exception as error:  # pylint: disable=broad-except
        log(traceback.format_exc(), xbmc.LOGERROR)
        dialog.ok(NAME, tr(30012) % error)


def _pick_zip():
    path = xbmcgui.Dialog().browseSingle(1, tr(30002), "files", ".zip")
    if not path:
        return None
    busy = xbmcgui.DialogProgressBG()
    busy.create(NAME, tr(30013))
    copy = ""
    try:
        local = xbmcvfs.translatePath(path)
        try:
            return source.from_zip(local)
        except OSError:
            # network path, or a folder Python may not read directly
            copy = xbmcvfs.translatePath("special://temp/skinshortcuts-migrate.zip")
            if not xbmcvfs.copy(path, copy):
                raise
            return source.from_zip(copy)
    except zipfile.BadZipFile:
        return []
    finally:
        if copy:
            xbmcvfs.delete(copy)
        busy.close()


def _pick_folder():
    path = xbmcgui.Dialog().browseSingle(0, tr(30003), "files")
    return source.search_folder(xbmcvfs.translatePath(path)) if path else None


def _migrate(found, skin_id, shortcuts, target):
    dialog = xbmcgui.Dialog()
    old = found[0]
    if len(found) > 1:
        picked = dialog.select(tr(30014), [data.name for data in found])
        if picked < 0:
            return
        old = found[picked]

    skins = old.skins()
    old_skin = skin_id
    if skins and skin_id not in skins:
        picked = 0 if len(skins) == 1 else dialog.select(tr(30015), skins)
        if picked < 0:
            return
        old_skin = skins[picked]

    version = xbmc.getInfoLabel("System.BuildVersion").split(".")[0]
    converter = Converter(old, SkinConfig(shortcuts), old_skin, xbmc.getLocalizedString,
                          has_image, int(version) if version.isdigit() else 21)
    menus = converter.run()
    summary = _summary(converter)
    log("%s (%s)\n%s" % (old.name, old_skin, summary))
    if not menus:
        dialog.ok(NAME, tr(30011))
        return

    dialog.textviewer(tr(30016), summary)
    question = tr(30018) if os.path.isfile(target) else tr(30017)
    if not dialog.yesno(NAME, question):
        return
    _save(target, menus)
    _rebuild()
    dialog.notification(NAME, tr(30019), ADDON.getAddonInfo("icon"))


def _summary(converter):
    report = converter.report
    lines = ["[B]%s[/B]" % tr(30020)]
    for key, count in report.menus:
        entry = key
        if "/" in key:
            menu, _, name = key.partition("/")
            item = next(i for i in converter.menus[menu]["items"] if i["name"] == name)
            default = next((d for d in converter.skin.menus.get(menu, []) if d.name == name), None)
            label = item.get("label") or (default.label if default else name)
            entry = "%s > %s" % (menu, converter.text(label))
        lines.append("- %s: %s" % (entry, tr(30021) % count))
    if report.widgets:
        kinds = {"skin": tr(30023), "path": tr(30024), "custom": tr(30025)}
        lines += ["", "[B]%s[/B]" % tr(30022)]
        lines += ["- %s: %s (%s)" % (item, widget, kinds[kind])
                  for item, widget, kind in report.widgets]
    if report.problems:
        texts = {"unused_menu": 30031, "unreadable": 30032, "missing_icon": 30033,
                 "widget": 30034, "background": 30035, "property": 30036}
        lines += ["", "[B]%s[/B]" % tr(30030)]
        lines += ["- %s: %s%s" % (tr(texts[code]), name, " (%s)" % detail if detail else "")
                  for code, name, detail in report.problems]
    return "\n".join(lines)


# --- repairing data of early version 3 betas ------------------------------------------------

def _shortcuts_backup(target):
    """The copy Skin Shortcuts itself made when it stopped reading the old names."""
    folder, name = os.path.split(target)
    return os.path.join(folder, "backups", name)


def _repairable(path, shortcuts):
    """(repaired menus, moved submenus, views) of a userdata file, None if nothing is to do."""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        menus, moved = repair(data.get("menus") or {}, SkinConfig(shortcuts))
    except Exception:  # pylint: disable=broad-except
        # must not block the other choices
        log("%s: %s" % (path, traceback.format_exc()), xbmc.LOGWARNING)
        return None
    return (menus, moved, data.get("views")) if moved else None


def _repair(path, target, menus, moved, views):
    dialog = xbmcgui.Dialog()
    lines = ["[B]%s[/B]" % tr(30040)]
    for label, count in moved:
        number = string_id(label)
        shown = xbmc.getLocalizedString(int(number)) if number else ""
        lines.append("- %s: %s" % (shown or label, tr(30041) % count))
    summary = "\n".join(lines)
    log("%s\n%s" % (path, summary))
    dialog.textviewer(tr(30016), summary)
    if not dialog.yesno(NAME, tr(30042) if path == target else tr(30043)):
        return
    _save(target, menus, views)
    _rebuild()
    dialog.notification(NAME, tr(30044), ADDON.getAddonInfo("icon"))


# --- saving and restoring -----------------------------------------------------------------

def _backups(target):
    folder, name = os.path.split(target)
    if not os.path.isdir(folder):
        return []
    return sorted((os.path.join(folder, f) for f in os.listdir(folder)
                   if f.startswith(name + ".migrate-")), reverse=True)


def _backup(target):
    if not os.path.isfile(target):
        return
    copy = "%s.migrate-%s" % (target, time.strftime("%Y%m%d-%H%M%S"))
    with open(target, "rb") as handle:
        content = handle.read()
    with open(copy, "wb") as handle:
        handle.write(content)
    for old in _backups(target)[BACKUPS_KEPT:]:
        os.remove(old)


def _write(target, content):
    os.makedirs(os.path.dirname(target), exist_ok=True)
    temp = target + ".tmp"
    with open(temp, "wb") as handle:
        handle.write(content)
    os.replace(temp, target)


def _save(target, menus, views=None):
    data = {"menus": menus}
    if views:
        data["views"] = views
    if os.path.isfile(target):
        # views are chosen elsewhere and did not exist in version 2
        try:
            with open(target, encoding="utf-8") as handle:
                views = json.load(handle).get("views")
            if views:
                data["views"] = views
        except (ValueError, AttributeError):
            log("existing userdata is unreadable, only the backup keeps it", xbmc.LOGWARNING)
    _backup(target)
    _write(target, json.dumps(data, indent=2).encode("utf-8"))


def _restore(target):
    backups = _backups(target)
    names = []
    for path in backups:
        stamp = path.rsplit("-", 2)[-2:]
        try:
            names.append(time.strftime("%d.%m.%Y %H:%M:%S",
                                       time.strptime("".join(stamp), "%Y%m%d%H%M%S")))
        except ValueError:
            names.append(os.path.basename(path))
    picked = xbmcgui.Dialog().select(tr(30004), names)
    if picked >= 0:
        with open(backups[picked], "rb") as handle:
            content = handle.read()
        _backup(target)
        _write(target, content)
        _rebuild()
        xbmcgui.Dialog().notification(NAME, tr(30026), ADDON.getAddonInfo("icon"))


def _rebuild():
    """Skin Shortcuts builds the menu from the new data and reloads the skin itself."""
    xbmc.executebuiltin("RunScript(script.skinshortcuts,type=buildxml,force=true)")
