# -*- coding: utf-8 -*-
"""Small XMLTV document writer shared by the provider adapters."""
import datetime
import os
from xml.sax.saxutils import escape, quoteattr

import xbmcaddon
import xbmcvfs

ADDON = xbmcaddon.Addon(id="service.takealug.epg-grabber")
ADDON_VERSION = ADDON.getAddonInfo("version")
DATA_PATH = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
guide_temp = os.path.join(DATA_PATH, "guide.xml")
epg = []


def _text(value):
    return escape("" if value is None else str(value), {'"': "&quot;"})


def xml_start():
    epg.clear()
    created = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    epg.append('<?xml version="1.0" encoding="UTF-8" ?>\n<!DOCTYPE tv SYSTEM "xmltv.dtd">\n')
    epg.append('<!-- created on %s -->\n' % _text(created))
    epg.append('<tv generator-info-name="Takealug EPG Grabber Ver. %s" generator-info-url="https://github.com/DeBaschdi/service.takealug.epg-grabber">\n' % _text(ADDON_VERSION))


def xml_channels_start(provider):
    epg.append('\n<!-- %s CHANNEL LIST -->\n' % _text(provider))


def xml_channels(channel_name, channel_id, channel_icon, lang, channel_number=""):
    epg.append('\t<channel id=%s>\n' % quoteattr(str(channel_id)))
    epg.append('\t\t<display-name lang=%s>%s</display-name>\n' % (quoteattr(str(lang)), _text(channel_name)))
    if channel_number:
        epg.append('\t\t<display-name>%s</display-name>\n' % _text(channel_number))
    if channel_icon:
        epg.append('\t\t<icon src=%s />\n' % quoteattr(str(channel_icon)))
    epg.append('\t</channel>\n')


def xml_broadcast_start(provider):
    epg.append('\n<!-- %s PROGRAMME LIST -->\n' % _text(provider))


def xml_end():
    epg.append('\n</tv>\n')
    os.makedirs(DATA_PATH, exist_ok=True)
    with open(guide_temp, "w", encoding="utf-8") as target:
        target.write("".join(epg))
