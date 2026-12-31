# -*- coding: utf8 -*-

# Copyright (C) 2015 - Philipp Temminghoff <phil65@kodi.tv>
# This program is Free Software see LICENSE file for details

import sys
from urllib.parse import parse_qsl, urlencode

import xbmc
import xbmcgui
import xbmcplugin

import AutoCompletion


def show_suggestions(handle, params):
    results = AutoCompletion.get_autocomplete_items(
        params.get("id", ""), params.get("limit", 10), source=params.get("source") or None
    )
    items = []
    for index, result in enumerate(results):
        query = urlencode({"info": "selectautocomplete", "id": result["search_string"]})
        path = "plugin://plugin.program.autocompletion/?" + query
        item = xbmcgui.ListItem(label=result["label"])
        item.setPath(path)
        item.setProperty("path", path)
        item.setProperty("index", str(index))
        item.setProperty("isPlayable", "false")
        items.append((path, item, False))
    if items:
        xbmcplugin.addDirectoryItems(handle, items, len(items))
    # The same query can come from different keyboards and different sources.
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def main(handle, query):
    params = dict(parse_qsl(query.lstrip("?"), keep_blank_values=True))
    action = params.get("info")
    if action == "selectautocomplete":
        # Complete the synchronous plugin call before sending text from default.py.
        if handle >= 0:
            xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem())
        text = params.get("id")
        if text and not xbmc.getCondVisibility("System.HasHiddenInput"):
            xbmcgui.Window(10000).setProperty("AutoCompletion.Selection", text)
            xbmc.executebuiltin("RunScript(plugin.program.autocompletion,select)")
    elif action == "autocomplete":
        show_suggestions(handle, params)
    elif handle >= 0:
        xbmcplugin.endOfDirectory(handle, succeeded=False)


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])
