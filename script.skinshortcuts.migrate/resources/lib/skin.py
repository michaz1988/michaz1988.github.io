# -*- coding: utf-8 -*-
"""Reads what the converter needs from a skin's version 3 shortcuts folder."""

import os
import xml.etree.ElementTree as ET


def _text(elem, tag):
    return (elem.findtext(tag) or "").strip()


def _root(folder, filename):
    path = os.path.join(folder, filename)
    if not os.path.isfile(path):
        return ET.Element("empty")
    return ET.parse(path).getroot()


class Item:
    """A default menu item."""

    def __init__(self, elem):
        self.name = (elem.get("name") or "").strip()
        self.label = _text(elem, "label")
        self.icon = _text(elem, "icon")
        self.thumb = _text(elem, "thumb")
        self.actions = [((a.text or "").strip(), (a.get("condition") or "").strip())
                        for a in elem.findall("action")]
        self.visible = " + ".join(v.text.strip() for v in elem.findall("visible") if v.text)
        self.submenu = (elem.get("submenu") or "").strip()
        self.widget = (elem.get("widget") or "").strip()
        self.properties = {p.get("name"): (p.text or "").strip()
                           for p in elem.findall("property") if p.get("name")}


class SkinConfig:
    """Menus, widgets, backgrounds and properties a skin defines."""

    def __init__(self, folder):
        root = _root(folder, "menus.xml")
        if root.tag != "menus":
            raise ValueError("menus.xml")
        self.menus = {m.get("name"): self._items(m) for m in root.findall("menu")}
        self.submenus = {m.get("name"): self._items(m) for m in root.findall("submenu")}
        # menus the skin opens per item, such as "{item}.1"
        self.item_menus = {e.get("menu") for e in root.iter() if "{item}" in (e.get("menu") or "")}

        self.widgets = [
            {"name": w.get("name"), "label": w.get("label") or "", "type": w.get("type") or "",
             "path": _text(w, "path")}
            for w in _root(folder, "widgets.xml").iter("widget") if w.get("name")
        ]
        self.backgrounds = [
            {"name": b.get("name"), "label": b.get("label") or "",
             "type": (b.get("type") or "static").lower(), "path": _text(b, "path")}
            for b in _root(folder, "backgrounds.xml").iter("background") if b.get("name")
        ]
        self.properties = {}
        schema = _root(folder, "properties.xml")
        for prop in schema.findall("property"):
            if prop.get("name"):
                self.properties[prop.get("name")] = [
                    (o.get("value") or "", o.get("label") or "") for o in prop.iter("option")
                ]

    @staticmethod
    def _items(menu):
        return [item for item in map(Item, menu.findall("item")) if item.name and item.label]

    def custom_widget(self):
        """The widget that shows items the user puts together, None if the skin has none."""
        return next((w for w in self.widgets if "customwidget" in w["path"].lower()), None)
