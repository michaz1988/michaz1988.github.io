# -*- coding: utf-8 -*-
"""TV Digital API adapter."""
import json
import urllib.parse
from datetime import datetime, timedelta, timezone

import requests
import sys

from resources.lib.grabber import ADDON, Programme, Provider, first_number, map_name, request_json, split_names, text, utc_time

NAME = "TV DIGITAL (DE)"
CHANNELS_URL = "https://mobile.tvdigital.de/appdata?appVersion=50&bundleId=de.funke.tvdigital"
PROGRAM_URL = "https://mobile.tvdigital.de/programbystation?data="
DETAIL_URL = "https://mobile.tvdigital.de/broadcastdetails?data="
SUFFIX = "&tmpl=app&device=androidv14&displayDensity=200&sdkInt=35"
HEADERS = {"user-agent": "PIT-TVdigital-Android/14", "accept-encoding": "gzip"}
CHANNEL_MAP = "https://raw.githubusercontent.com/sunsettrack4/config_files/master/tvs_channels.json"


def channels():
    rows = request_json(requests, "get", CHANNELS_URL, headers=HEADERS)["channels"]
    return [{"contentId": row["id"], "name": row["name"],
             "pictures": [{"href": "https://sender.epglogos.de/240x200/" + row.get("img", "")}]} for row in rows]


def channel_id(item):
    return map_name(item.get("name"), ADDON.getSetting("tvdDE_channel_format"), CHANNEL_MAP, "de", "channels")


def parse(row):
    people = row.get("G") or []
    directors, actors = [], []
    for name, role in zip(people[::2], people[1::2]):
        (directors if role == "Regie" else actors).append(text(name) if role == "Regie" else "%s als %s" % (text(name), text(role)))
    description = (text(row.get("o")) + "\n" if row.get("o") else "") + "\n".join(text(v) for v in row.get("H") or [])
    return Programme(channel=text(row.get("n")), title=text(row.get("title")),
        start=utc_time(row["startTime"]), stop=utc_time(row["z"]), desc=description or "No Program Information available",
        country=text(row.get("u")), picture=text(row.get("w")), subtitle=text(row.get("E")),
        genres=split_names(row.get("t")), date=text(row.get("v")) if row.get("v") else "", season=first_number(row.get("B")),
        episode=first_number(row.get("C")), age_rating=first_number(row.get("K")), directors=directors, actors=actors)


def programmes(item, days):
    start = datetime.now(timezone.utc) - timedelta(days=1)
    stamps = [int((start + timedelta(days=n)).timestamp()) for n in range(days + 1)]
    output = []
    session = requests.Session()
    for stamp in stamps:
        params = '{"date":%s,"channels":[%s]}' % (stamp, item["contentId"])
        overview = request_json(session, "get", PROGRAM_URL + urllib.parse.quote(params) + SUFFIX, headers=HEADERS)
        ids = [broadcast["id"] for station in overview for broadcast in station.get("broadcasts", [])]
        if not ids:
            continue
        detail = '{"broadcasts":%s}' % json.dumps(ids)
        rows = request_json(session, "get", DETAIL_URL + urllib.parse.quote(detail) + SUFFIX, headers=HEADERS)
        for row in rows:
            try:
                output.append(parse(row))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
    return output


_runtime = Provider("tvdDE", NAME, channels, programmes, map_channel=channel_id)
get_channellist = lambda: {"channellist": channels()}
select_channels = _runtime.select
startup = _runtime.startup
create_xml_channels = _runtime.create_channels
create_xml_broadcast = _runtime.create_programmes

if len(sys.argv) > 1 and sys.argv[1] == "select_channels_tvdDE":
    select_channels()
