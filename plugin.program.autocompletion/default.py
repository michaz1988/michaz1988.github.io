# -*- coding: utf8 -*-

# Copyright (C) 2015 - Philipp Temminghoff <phil65@kodi.tv>
# This program is Free Software see LICENSE file for details

import json
import sys

import xbmc
import xbmcaddon
import xbmcgui


def select_suggestion():
    home = xbmcgui.Window(10000)
    text = home.getProperty("AutoCompletion.Selection")
    home.clearProperty("AutoCompletion.Selection")
    if not text or not xbmc.getCondVisibility("Window.IsVisible(virtualkeyboard)"):
        return
    if xbmc.getCondVisibility("System.HasHiddenInput"):
        return
    response = xbmc.executeJSONRPC(json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "Input.SendText",
        "params": {"text": text, "done": False},
    }))
    if "result" in json.loads(response) and xbmc.getCondVisibility("Window.IsVisible(virtualkeyboard)"):
        xbmc.executebuiltin("SetFocus(300)")


if __name__ == "__main__":
    if sys.argv[1:2] == ["select"]:
        select_suggestion()
    else:
        xbmcaddon.Addon().openSettings()
