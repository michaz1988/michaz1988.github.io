# -*- coding: utf-8 -*-
import xbmcaddon

_ADDON = xbmcaddon.Addon('plugin.video.tools')


def L(string_id):
	return _ADDON.getLocalizedString(string_id)
