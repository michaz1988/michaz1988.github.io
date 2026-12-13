# -*- coding: utf-8 -*-
"""Swisscom TV catalog adapter."""
import sys
from datetime import datetime, timedelta, timezone
import requests

from resources.lib.grabber import ADDON, Programme, Provider, first_number, map_name, request_json, split_names, text, utc_time

NAME = "SWISSCOM (CH)"
BASE = "https://services.sg101.prd.sctv.ch"
CHANNELS_URL = BASE + "/portfolio/tv/channels"
CHANNEL_MAP = "https://raw.githubusercontent.com/sunsettrack4/config_files/master/swc_channels.json"
GENRE_MAP = "https://raw.githubusercontent.com/sunsettrack4/config_files/master/swc_genres.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:75.0) Gecko/20100101 Firefox/75.0", "Accept-Encoding": "gzip"}


def channels():
    rows = request_json(requests, "get", CHANNELS_URL, headers=HEADERS)
    return [{"contentId": row["Identifier"], "name": row["Title"], "pictures": [{"href": BASE + "/content/images/tv/channel/%s_image_7_w90.png" % row["Identifier"]}]} for row in rows]


def channel_id(item):
    return map_name(item.get("name"), ADDON.getSetting("swcCH_channel_format"), CHANNEL_MAP, "ch", "channels")


def programmes(item, days):
    now = datetime.now(timezone.utc)
    start = (now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)).strftime("%Y%m%d%H%M")
    end = (now.replace(hour=23, minute=59, second=0, microsecond=0) + timedelta(days=days)).strftime("%Y%m%d%H%M")
    url = "%s/catalog/tv/channels/list/end=%s;ids=%s;level=normal;start=%s" % (BASE, end, item["contentId"], start)
    data = request_json(requests, "get", url, headers=HEADERS)
    rows = data.get("Nodes", {}).get("Items", [{}])[0].get("Content", {}).get("Nodes", {}).get("Items", [])
    output = []
    for row in rows:
        try:
            content = row.get("Content", {})
            description = content.get("Description", {})
            avail = (row.get("Availabilities") or [{}])[0]
            series = content.get("Series") or {}
            nodes = content.get("Nodes", {}).get("Items", [])
            picture = BASE + "/content/images%s_w1920.png" % nodes[0].get("ContentPath", "") if nodes else ""
            relations = row.get("Relations") or []
            genres = [text(rel.get("TargetIdentifier")) for rel in relations if rel.get("Role") == "Genre"]
            if ADDON.getSetting("swcCH_genre_format") == "eit":
                genres = [map_name(g, "eit", GENRE_MAP, "ch", "categories") for g in genres]
            directors, actors = [], []
            for relation in relations:
                role = relation.get("Role")
                person = relation.get("TargetNode", {}).get("Content", {}).get("Description", {})
                name = " ".join(filter(None, (text(person.get("FirstName")), text(person.get("LastName")))))
                if role == "Director" and name:
                    directors.append(name)
                elif role == "Actor" and name:
                    actors.append(name)
            output.append(Programme(channel="", title=text(description.get("Title")), start=utc_time(avail["AvailabilityStart"]),
                stop=utc_time(avail["AvailabilityEnd"]), desc=text(description.get("Summary")), country=text(description.get("Country")),
                picture=picture, subtitle=text(description.get("Subtitle")), genres=genres,
                date=text(description.get("ReleaseDate")).split("-")[0], season=first_number(series.get("Season")),
                episode=first_number(series.get("Episode")), age_rating=first_number(description.get("AgeRestrictionRating")),
                star_rating=text(description.get("Rating")), directors=directors, actors=actors))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return output


_runtime = Provider("swcCH", NAME, channels, programmes, language="ch", map_channel=channel_id)
get_channellist = lambda: {"channellist": channels()}
select_channels = _runtime.select
startup = _runtime.startup
create_xml_channels = _runtime.create_channels
create_xml_broadcast = _runtime.create_programmes

if len(sys.argv) > 1 and sys.argv[1] == "select_channels_swcCH":
    select_channels()
