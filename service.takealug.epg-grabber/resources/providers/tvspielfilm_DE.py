# -*- coding: utf-8 -*-
"""TV Spielfilm API adapter."""
import sys
import time
from datetime import datetime, timezone
import requests

from resources.lib.grabber import ADDON, Programme, Provider, first_number, map_name, request_json, split_names, text, utc_time

NAME = "TV SPIELFILM (DE)"
CHANNELS_URL = "https://rhea-export.tvspielfilm.de/channels/epg"
PROGRAM_URL = "https://rhea-export.tvspielfilm.de/epg_listing/program_day/channel"
HEADERS = {"user-agent": "Dart/3.5 (dart:io)", "content-type": "application/json", "accept-encoding": "gzip"}
CHANNEL_MAP = "https://raw.githubusercontent.com/sunsettrack4/config_files/master/tvs_channels.json"
GENRE_MAP = "https://raw.githubusercontent.com/sunsettrack4/config_files/master/tvs_genres.json"


def channels():
    rows = request_json(requests, "get", CHANNELS_URL)["data"]["data_list"]
    return [{"contentId": str(row["id"]), "name": row["name"],
        "pictures": [{"href": "https://raw.githubusercontent.com/michaz1988/epg/refs/heads/main/tvs-logos/%s.png" % row["id"]}]} for row in rows]


def channel_id(item):
    return map_name(item.get("name"), ADDON.getSetting("tvsDE_channel_format"), CHANNEL_MAP, "de", "channels")


def programmes(item, days):
    output, seen = [], set()
    stamp = int(time.time()) - 600
    for offset in range(days):
        data = request_json(requests, "post", PROGRAM_URL, headers=HEADERS,
            json={"channel_id": item["contentId"], "timestamp_selected": stamp + offset * 86400})
        groups = data.get("data", {}).get("data_list", [])
        rows = groups[0].get("broadcasts", []) if groups else []
        for row in rows:
            try:
                summary = row.get("summary") or {}
                description = "\n".join(text(summary.get(k)) for k in ("intro", "body", "conclusion") if text(summary.get(k)))
                info = row.get("production_information") or {}
                cast = info.get("cast") or []
                actors = ["%s als %s" % (text(person.get("name")), text(person.get("role"))) for person in cast if person.get("name")]
                countries = info.get("countries") or []
                country = ", ".join(text(value) for value in countries) if isinstance(countries, list) else text(countries)
                age = next((text(label).split()[-1] for label in row.get("labels") or [] if "FSK" in text(label)), "")
                images = row.get("images") or []
                picture = "https://img.tvspielfilm.de" + images[0].get("relative_path", "") if images else ""
                genres = split_names(info.get("print_genre"))
                if ADDON.getSetting("tvsDE_genre_format") == "eit":
                    genres = [map_name(g, "eit", GENRE_MAP, "de", "categories") for g in genres]
                start, stop = utc_time(row["start_time"]), utc_time(row["end_time"])
                if start in seen:
                    continue
                seen.add(start)
                output.append(Programme(channel="", title=text(row.get("title")), start=start, stop=stop,
                    desc=description or "No Program Information available", country=country,
                    picture=picture, subtitle=text(info.get("episode_label")), genres=genres, date=text(info.get("year")),
                    season=first_number(row.get("seasonNumber")), episode=first_number(row.get("episodeNumber")), age_rating=age,
                    directors=split_names(row.get("director")), actors=actors))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
    return output


_runtime = Provider("tvsDE", NAME, channels, programmes, map_channel=channel_id)
get_channellist = lambda: {"channellist": channels()}
select_channels = _runtime.select
startup = _runtime.startup
create_xml_channels = _runtime.create_channels
create_xml_broadcast = _runtime.create_programmes

if len(sys.argv) > 1 and sys.argv[1] == "select_channels_tvsDE":
    select_channels()
