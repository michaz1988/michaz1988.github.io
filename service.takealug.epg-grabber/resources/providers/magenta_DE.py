# -*- coding: utf-8 -*-
"""Magenta TV API adapter."""
import json
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
import requests

from resources.lib.grabber import ADDON, Programme, Provider, map_name, request_json, split_names, text, utc_time

NAME = "MAGENTA TV (DE)"
AUTH_URL = "https://api.prod.sngtv.magentatv.de/EPG/JSON/Authenticate"
CHANNELS_URL = "https://api.prod.sngtv.magentatv.de/EPG/JSON/AllChannel"
DATA_URL = "https://api.prod.sngtv.magentatv.de/EPG/JSON/PlayBillList?userContentFilter=241221015&sessionArea=1&SID=ottall&T=PC_firefox_75"
CHANNELS_MAP = "https://raw.githubusercontent.com/sunsettrack4/config_files/master/tkm_channels.json"
GENRES_MAP = "https://raw.githubusercontent.com/sunsettrack4/config_files/master/tkm_genres.json"
HEADERS = {"Host": "api.prod.sngtv.magentatv.de", "origin": "https://web.magentatv.de", "referer": "https://web.magentatv.de/",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/132.0.0.0 Safari/537.36",
    "Accept": "application/json", "Accept-Language": "de,en-US;q=0.7,en;q=0.3", "Accept-Encoding": "gzip, deflate, br"}


def session():
    client = requests.Session()
    payload = {"areaid": "1", "cnonce": "c4b11948545fb3089720dd8b12c81f8e", "mac": str(uuid.uuid4()),
        "preSharedKeyID": "NGTV000001", "subnetId": "4901", "templatename": "NGTV", "terminalid": str(uuid.uuid4()),
        "terminaltype": "WEB-MTV", "terminalvendor": "WebTV", "timezone": "UTC", "usergroup": "-1", "userType": 3, "utcEnable": 1}
    for attempt in range(120):
        result = request_json(client, "post", AUTH_URL, data=json.dumps(payload), headers=HEADERS, attempts=3, timeout=10)
        if text(result.get("retcode", "0")) != "-2":
            token = client.cookies.get("CSRFSESSION")
            if not token:
                raise RuntimeError("Magenta authentication returned no CSRF cookie")
            client.headers.update({"X_CSRFToken": token})
            return client
        time.sleep(0.1)
    raise RuntimeError("Magenta authentication did not return a session")


def channel_rows(client):
    payload = {"properties": [{"name": "logicalChannel", "include": "/channellist/logicalChannel/contentId,/channellist/logicalChannel/name,/channellist/logicalChannel/pictures/picture/imageType,/channellist/logicalChannel/pictures/picture/href"}],
        "metaDataVer": "Channel/1.1", "channelNamespace": "2", "filterlist": [{"key": "IsHide", "value": "-1"}], "returnSatChannel": "0"}
    return request_json(client, "post", CHANNELS_URL, json=payload, headers=HEADERS).get("channellist", [])


def channels():
    rows = channel_rows(session())
    result = []
    for row in rows:
        images = row.get("pictures") or []
        icon = next((text(img.get("href")) for img in images if text(img.get("imageType")) == "15"), "")
        result.append({"contentId": str(row["contentId"]), "name": row["name"], "pictures": [{"href": icon}]})
    return result


def channel_id(item):
    return map_name(item.get("name"), ADDON.getSetting("magentaDE_channel_format"), CHANNELS_MAP, "de", "channels")


def programmes(item, days):
    start = (datetime.now(timezone.utc).replace(hour=0, minute=0, second=1, microsecond=0) - timedelta(days=1)).strftime("%Y%m%d%H%M%S")
    end = (datetime.now(timezone.utc).replace(hour=23, minute=59, second=59, microsecond=0) + timedelta(days=days)).strftime("%Y%m%d%H%M%S")
    client = session()
    payload = {"channelid": item["contentId"], "type": "2", "offset": "0", "count": "-1", "isFillProgram": "1",
        "properties": '[{"name":"playbill","include":"ratingForeignsn,id,channelid,name,subName,starttime,endtime,cast,casts,country,producedate,ratingid,pictures,type,introduce,foreignsn,seriesID,genres,subNum,seasonNum"}]',
        "endtime": end, "begintime": start}
    rows = request_json(client, "post", DATA_URL, json=payload, headers=HEADERS).get("playbilllist", [])
    output = []
    for row in rows:
        try:
            pic = (row.get("pictures") or [])[1].get("href", "")
        except (IndexError, TypeError):
            pic = ""
        start_value, stop_value = row["starttime"], row["endtime"]
        start_value = datetime.strptime(text(start_value).replace(" UTC", ""), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        stop_value = datetime.strptime(text(stop_value).replace(" UTC", ""), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        cast = row.get("cast") or {}
        genres = split_names(row.get("genres"))
        if ADDON.getSetting("magentaDE_genre_format") == "eit":
            genres = [map_name(g, "eit", GENRES_MAP, "de", "categories") for g in genres]
        age = text(row.get("ratingid"))
        output.append(Programme(channel="", title=text(row.get("name")), start=utc_time(start_value.isoformat()), stop=utc_time(stop_value.isoformat()),
            desc=text(row.get("introduce")), country=text(row.get("country")).upper(), picture=pic, subtitle=text(row.get("subName")),
            genres=genres, date=text(row.get("producedate")).split("-")[0], season=text(row.get("seasonNum")), episode=text(row.get("subNum")),
            age_rating="" if age == "-1" else age, directors=split_names(cast.get("director")), producers=split_names(cast.get("producer")),
            actors=[text(person.get("castName")) for person in row.get("casts") or []]))
    return output


_runtime = Provider("magentaDE", NAME, channels, programmes, map_channel=channel_id)
get_channellist = lambda: {"channellist": channels()}
select_channels = _runtime.select
startup = _runtime.startup
create_xml_channels = _runtime.create_channels
create_xml_broadcast = _runtime.create_programmes

if len(sys.argv) > 1 and sys.argv[1] == "select_channels_magentaDE":
    select_channels()
