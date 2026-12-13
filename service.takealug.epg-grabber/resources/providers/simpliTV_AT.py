# -*- coding: utf-8 -*-
"""simpliTV API adapter."""
import sys
from datetime import datetime, timedelta, timezone
import requests

from resources.lib.grabber import Programme, Provider, request_json, split_names, text, utc_time

NAME = "simpliTV (AT)"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/110.0",
    "Content-type": "application/json;charset=utf-8", "X-Api-Date-Format": "iso", "X-Api-Camel-Case": "true",
    "referer": "https://streaming.simpli.at/", "X-Tenant-Codename": "simplitv"}
EPG_URL = "https://api.app.austrostream.at/v1/EpgTile/FilterProgramTiles"
TILES_URL = "https://api.app.austrostream.at/v2/Tile/GetTiles"


def window(days):
    start = datetime.now(timezone.utc) - timedelta(days=1)
    end = start + timedelta(days=days + 1)
    return start.strftime("%Y-%m-%dT%H:%M:00.000Z"), end.strftime("%Y-%m-%dT%H:%M:00.000Z")


def fetch_tiles(payload):
    return request_json(requests, "post", TILES_URL, headers=HEADERS, json=payload).get("tiles", [])


def channels():
    start, end = window(0)
    programs = request_json(requests, "post", EPG_URL, headers=HEADERS,
        json={"platformCodename": "www", "from": start, "to": end}).get("programs", {})
    ids = [row[0]["id"] for row in programs.values() if row]
    tiles = fetch_tiles({"platformCodename": "www", "requestedTiles": [{"id": value} for value in ids]})
    return [{"contentId": row["tileChannel"]["codename"], "name": row["tileChannel"]["title"],
        "pictures": [{"href": row["tileChannel"].get("logoUrl", "")}]} for row in tiles if row.get("tileChannel")]


def parse(row):
    people = row.get("people") or []
    directors, producers, actors = [], [], []
    for person in people:
        name = text(person.get("fullName"))
        role = text(person.get("roleCodename"))
        if role == "director" or person.get("roleName") == "Regie":
            directors.append(name)
        elif role == "actor":
            actors.append(name)
        elif person.get("roleName") == "Produzent":
            producers.append(name)
    images = row.get("images") or []
    categories = row.get("categories") or []
    return Programme(channel="", title=text(row.get("title")), start=utc_time(row["start"]), stop=utc_time(row["stop"]),
        desc=text(row.get("description")), country=", ".join(text(c.get("name")) for c in row.get("countries") or []),
        picture=text(images[0].get("url")) if images else "", subtitle=text(row.get("subTitle")),
        genres=[text(categories[-1].get("name"))] if categories else [],
        date=text(row.get("date")) if row.get("date") not in (0, "0") else "",
        season=text(row.get("seasonNumber")), episode=text(row.get("episodeNumber")),
        directors=directors, producers=producers, actors=actors)


def programmes(item, days):
    start, end = window(days)
    ids_by_channel = request_json(requests, "post", EPG_URL, headers=HEADERS,
        json={"platformCodename": "www", "from": start, "to": end}).get("programs", {})
    content_id = text(item["contentId"])
    ids = [row["id"] for key, rows in ids_by_channel.items() if text(key) == content_id for row in rows]
    tiles = fetch_tiles({"platformCodename": "www", "requestedTiles": [{"id": value} for value in ids]})
    output = []
    for tile in tiles:
        try:
            output.append(parse(tile))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return output


_runtime = Provider("simpliAT", NAME, channels, programmes)
get_channellist = lambda: {"channellist": channels()}
select_channels = _runtime.select
startup = _runtime.startup
create_xml_channels = _runtime.create_channels
create_xml_broadcast = _runtime.create_programmes

if len(sys.argv) > 1 and sys.argv[1] == "select_channels_simpliAT":
    select_channels()
