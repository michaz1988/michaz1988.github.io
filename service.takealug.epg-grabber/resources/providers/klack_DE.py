# -*- coding: utf-8 -*-
"""Klack Android API adapter."""
import hashlib
import json
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
import requests

from resources.lib.grabber import Programme, Provider, request_json, split_names, text, utc_time

NAME = "KLACK (DE)"
HEADERS = {"User-Agent": "PIT-Klack-Android/18", "Accept-Encoding": "gzip"}
CHANNELS_URL = "https://mobile.klack.de/appdata?appVersion=104&bundleId=proofit.klack.phone"


def channels():
    rows = request_json(requests, "get", CHANNELS_URL, headers=HEADERS)["channels"]
    return [{"contentId": str(row["id"]), "name": row["name"],
             "pictures": [{"href": "https://imagesmobile.klack.de/images/stories/stations/app/svg/" + row.get("imgActive", "")}]} for row in rows]


def api_url(params):
    action = "getProgramByChannel" if "date" in params else "getBroadcastDetails"
    checksum = hashlib.sha256(("Kdfdfk599smd83x0LLacde27khF84Dn87sj3JJhdlooe" + action + params).encode("utf-8")).hexdigest()
    return "https://mobile.klack.de/api/Android/2/%s.json?checksum=%s&params=%s" % (action, checksum, urllib.parse.quote(params))


def parse(row):
    start = row.get("startTime")
    stop = row.get("z")
    authors = row.get("G") or []
    directors, actors = [], []
    for name, role in zip(authors[::2], authors[1::2]):
        (directors if role == "Regie" else actors).append(text(name) if role == "Regie" else "%s als %s" % (text(name), text(role)))
    description = (text(row.get("o")) + "\n" if row.get("o") else "") + "\n".join(text(v) for v in row.get("H") or [])
    return Programme(channel=text(row.get("n")), title=text(row.get("title")), start=utc_time(start), stop=utc_time(stop),
        desc=description or "No Program Information available", country=text(row.get("u")), picture=text(row.get("w")), subtitle=text(row.get("E")),
        genres=split_names(row.get("t")), date=text(row.get("v")), season=text(row.get("B")), episode=text(row.get("C")),
        age_rating=text(row.get("K")), directors=directors, actors=actors)


def programmes(item, days):
    start = datetime.now(timezone.utc) - timedelta(days=1)
    session, output = requests.Session(), []
    for offset in range(days + 1):
        stamp = int((start + timedelta(days=offset)).timestamp())
        params = '{"date":%s,"channels":[%s]}' % (stamp, item["contentId"])
        schedule = request_json(session, "get", api_url(params), headers=HEADERS)
        ids = [b["id"] for station in schedule for b in station.get("broadcasts", [])]
        if not ids:
            continue
        details = request_json(session, "get", api_url('{"broadcasts":%s}' % json.dumps(ids)), headers=HEADERS)
        for row in details:
            try:
                output.append(parse(row))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
    return output


_runtime = Provider("klackDE", NAME, channels, programmes)
get_channellist = lambda: {"channellist": channels()}
select_channels = _runtime.select
startup = _runtime.startup
create_xml_channels = _runtime.create_channels
create_xml_broadcast = _runtime.create_programmes

if len(sys.argv) > 1 and sys.argv[1] == "select_channels_klackDE":
    select_channels()
