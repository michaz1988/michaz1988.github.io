# -*- coding: utf-8 -*-
"""TV-MEDIA Austria adapter (same public schedule API as TV Digital)."""
import json
import urllib.parse
from datetime import datetime, timedelta, timezone
import requests
import sys

from resources.lib.grabber import Programme, Provider, request_json, split_names, text, utc_time

NAME = "TV MEDIA (AT)"
CHANNELS_URL = "https://api-tvm.programme-tv.net/v2/channels.json?limit=auto"
PROGRAM_URL = "https://mobile.tvdigital.de/programbystation?data="
DETAIL_URL = "https://mobile.tvdigital.de/broadcastdetails?data="
SUFFIX = "&tmpl=app&device=androidv14&displayDensity=200&sdkInt=35"
HEADERS = {"user-agent": "TV-MEDIA_6.7.4_6070402____Android_15_35____mobile_Xiaomi_23078PND5G_density_3.0____okhttp_4.12.0_", "accept-encoding": "gzip"}


def channels():
    rows = request_json(requests, "get", CHANNELS_URL, headers=HEADERS)["data"]["items"]
    out = []
    for row in rows:
        image = text((row.get("image") or {}).get("urlTemplate"))
        image = image.replace("{transformation}", "fit").replace("{width}x{height}/{parameters}/{title}.png", "180x180/_/image.png")
        out.append({"contentId": str(row["id"]), "name": row["title"], "pictures": [{"href": image}]})
    return out


def parse(row):
    people = row.get("G") or []
    directors, actors = [], []
    for name, role in zip(people[::2], people[1::2]):
        (directors if role == "Regie" else actors).append(text(name) if role == "Regie" else "%s als %s" % (text(name), text(role)))
    description = (text(row.get("o")) + "\n" if row.get("o") else "") + "\n".join(text(v) for v in row.get("H") or [])
    return Programme(channel=text(row.get("n")), title=text(row.get("title")), start=utc_time(row["startTime"]), stop=utc_time(row["z"]),
        desc=description or "No Program Information available", country=text(row.get("u")), picture=text(row.get("w")), subtitle=text(row.get("E")),
        genres=split_names(row.get("t")), date=text(row.get("v")), season=text(row.get("B")), episode=text(row.get("C")),
        age_rating=text(row.get("K")), directors=directors, actors=actors)


def programmes(item, days):
    start = datetime.now(timezone.utc) - timedelta(days=1)
    session, output = requests.Session(), []
    for n in range(days + 1):
        stamp = int((start + timedelta(days=n)).timestamp())
        params = '{"date":%s,"channels":[%s]}' % (stamp, item["contentId"])
        overview = request_json(session, "get", PROGRAM_URL + urllib.parse.quote(params) + SUFFIX, headers=HEADERS)
        ids = [b["id"] for station in overview for b in station.get("broadcasts", [])]
        if not ids:
            continue
        rows = request_json(session, "get", DETAIL_URL + urllib.parse.quote('{"broadcasts":%s}' % json.dumps(ids)) + SUFFIX, headers=HEADERS)
        for row in rows:
            try:
                output.append(parse(row))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
    return output


_runtime = Provider("tvmAT", NAME, channels, programmes)
get_channellist = lambda: {"channellist": channels()}
select_channels = _runtime.select
startup = _runtime.startup
create_xml_channels = _runtime.create_channels
create_xml_broadcast = _runtime.create_programmes

if len(sys.argv) > 1 and sys.argv[1] == "select_channels_tvmAT":
    select_channels()
