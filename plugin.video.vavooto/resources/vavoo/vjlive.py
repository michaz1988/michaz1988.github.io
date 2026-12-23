# -*- coding: utf-8 -*-
from vavoo.utils import *
import threading

# Kennung der zuletzt gestarteten Live-Wiedergabe. Startet der Nutzer einen
# anderen Sender, ueberschreibt dessen Aufruf die Kennung, und der Waechter des
# alten Senders beendet sich, statt im Hintergrund weiterzuwechseln.
_LIVE_SESSION_PROPERTY = "%s.live_session" % addonID
# Fernsteuerung durch den Skin (Mimic-LR): Solange ACTIVE gesetzt ist, schreiben die
# OSD-Tasten "vor"/"zurueck" next bzw. prev in COMMAND, statt PlayerControl zu rufen.
# ACTIVE enthaelt die Sitzungskennung, damit nur der eigene Waechter sie loescht.
_LIVE_ACTIVE_PROPERTY = "%s.live_active" % addonID
_LIVE_COMMAND_PROPERTY = "%s.live_cmd" % addonID

chanicons = ['13thstreet.png', '3sat.png', 'animalplanet.png', 'anixe.png', 'ard.png', 'ardalpha.png', 'arte.png', 'atv.png', 'atv2.png', 'automotorsport.png', 'axnblack.png', 'axnwhite.png', 'br.png', 'cartoonito.png', 'cartoonnetwork.png', 'comedycentral.png', 'curiositychannel.png', 'fix&foxi.png', 'dazn1.png', 'dazn2.png', 'deluxemusic.png', 'nationalgeographic.png', 'dmax.png', 'eurosport1.png', 'eurosport2.png', 'nickjunior.png', 'superrtl.png', 'heimatkanal.png', 'history.png', 'hr.png', 'jukebox.png', 'kabel1doku.png', 'pro7.png', 'pro7maxx.png', 'pro7fun.png', 'rtl2.png', 'kika.png', 'kinowelt.png', 'mdr.png', 'universaltv.png', 'discovery.png', 'mtv.png', 'n24doku.png', 'natgeowild.png', 'sky1.png', 'ndr.png', 'nickelodeon.png', 'nitro.png', 'romancetv.png', 'ntv.png', 'one.png', 'orf1.png', 'orf2.png', 'orf3.png', 'orfsportplus.png', 'phoenix.png', 'geotv.png', 'puls24.png', 'puls4.png', 'rbb.png', 'ric.png', 'motorvision.png', 'rtl.png', 'rtlcrime.png', 'rtlliving.png', 'kabel1.png', 'rtlpassion.png', 'rtlup.png', 'sat1.png', 'sat1emotions.png', 'sat1gold.png', 'servustv.png', 'silverline.png', 'sixx.png', 'skyatlantic.png', 'skycinemaaction.png', 'skycinemaclassics.png', 'skycinemafamily.png', 'skycinemahighlights.png', 'skycinemapremieren.png', 'skycrime.png', 'skydocumentaries.png', 'skykrimi.png', 'skynature.png', 'skyreplay.png', 'skyshowcase.png', 'spiegelgeschichte.png', 'kabel1classics.png', 'sport1.png', 'sportdigital.png', 'swr.png', 'syfy.png', 'tagesschau24.png', 'tele5.png', 'tlc.png', 'toggoplus.png', 'crime+investigation.png', 'vox.png', 'voxup.png', 'warnertvcomedy.png', 'warnertvfilm.png', 'warnertvserie.png', 'wdr.png', 'welt.png', 'weltderwunder.png', 'zdf.png', 'zdfinfo.png', 'zdfneo.png', 'zeeone.png', 'skycinemathriller.png']

def get_stream_source(link):
	if not link:
		return ""
	if isinstance(link, dict):
		if link.get("source") in ("lite", "2ix2") or link.get("stream_type") in ("2ix2", "nydus"):
			return "2ix2"
		return "STALKER"
	elif isinstance(link, str):
		if is_vavoo_live_link(link):
			return "VAVOO"
		elif "2ix2" in link.lower() or "nydus" in link.lower():
			return "2ix2"
		return "STALKER"
	return "VAVOO"

TS_AUDIO_STREAM_TYPES = {0x03, 0x04, 0x0F, 0x11, 0x81, 0x87}
TS_AUDIO_DESCRIPTOR_TYPES = {0x6A: 0x81, 0x7A: 0x87, 0x7C: 0x0F}
TS_AUDIO_PROBE_BYTES = 512 * 1024

def _ts_payload(packet):
	if len(packet) != 188 or packet[0] != 0x47 or packet[1] & 0x80:
		return None, False
	if not packet[3] & 0x10:
		return b"", bool(packet[1] & 0x40)
	offset = 4
	if packet[3] & 0x20:
		offset += 1 + packet[4]
	if offset > 188:
		return None, False
	return packet[offset:], bool(packet[1] & 0x40)

def _ts_section(payload, payload_start):
	if not payload_start or not payload:
		return None
	pointer = payload[0]
	start = 1 + pointer
	if start + 3 > len(payload):
		return None
	length = 3 + (((payload[start + 1] & 0x0F) << 8) | payload[start + 2])
	if length < 8 or start + length > len(payload):
		return None
	return payload[start:start + length]

def _ts_audio_pids(data, sync):
	pmt_pids = set()
	audio = {}
	packets = [data[pos:pos + 188] for pos in range(sync, len(data) - 187, 188)]
	for packet in packets:
		pid = ((packet[1] & 0x1F) << 8) | packet[2]
		if pid != 0:
			continue
		payload, start = _ts_payload(packet)
		section = _ts_section(payload, start)
		if not section or section[0] != 0x00:
			continue
		end = len(section) - 4
		for pos in range(8, end - 3, 4):
			program = (section[pos] << 8) | section[pos + 1]
			if program:
				pmt_pids.add(((section[pos + 2] & 0x1F) << 8) | section[pos + 3])
	for packet in packets:
		pid = ((packet[1] & 0x1F) << 8) | packet[2]
		if pid not in pmt_pids:
			continue
		payload, start = _ts_payload(packet)
		section = _ts_section(payload, start)
		if not section or section[0] != 0x02 or len(section) < 16:
			continue
		program_info_length = ((section[10] & 0x0F) << 8) | section[11]
		pos = 12 + program_info_length
		end = len(section) - 4
		while pos + 5 <= end:
			stream_type = section[pos]
			stream_pid = ((section[pos + 1] & 0x1F) << 8) | section[pos + 2]
			info_length = ((section[pos + 3] & 0x0F) << 8) | section[pos + 4]
			descriptors = section[pos + 5:pos + 5 + info_length]
			desc_pos = 0
			descriptor_type = None
			while desc_pos + 2 <= len(descriptors):
				tag = descriptors[desc_pos]
				size = descriptors[desc_pos + 1]
				if tag in TS_AUDIO_DESCRIPTOR_TYPES:
					descriptor_type = TS_AUDIO_DESCRIPTOR_TYPES[tag]
				desc_pos += 2 + size
			if stream_type in TS_AUDIO_STREAM_TYPES:
				audio[stream_pid] = stream_type
			elif stream_type == 0x06 and descriptor_type is not None:
				audio[stream_pid] = descriptor_type
			pos += 5 + info_length
	return packets, audio

def _valid_audio_frame(data, stream_type):
	# PES header entfernen; mehrere Sync-Treffer verhindern, dass ein zufaelliges
	# Bytepaar als funktionierende Audiospur gilt.
	if data.startswith(b"\x00\x00\x01") and len(data) >= 9:
		data = data[9 + data[8]:]
	hits = 0
	for pos in range(max(0, len(data) - 7)):
		valid = False
		if stream_type in (0x81, 0x87, 0x06) and data[pos:pos + 2] == b"\x0b\x77":
			valid = data[pos + 5] >> 3 <= 16
		elif stream_type == 0x0F and data[pos] == 0xFF and data[pos + 1] & 0xF6 == 0xF0:
			freq = (data[pos + 2] >> 2) & 0x0F
			channels = ((data[pos + 2] & 1) << 2) | (data[pos + 3] >> 6)
			valid = freq < 13 and channels > 0
		elif stream_type == 0x11 and data[pos] == 0x56 and data[pos + 1] & 0xE0 == 0xE0:
			valid = True
		elif stream_type in (0x03, 0x04) and data[pos] == 0xFF and data[pos + 1] & 0xE0 == 0xE0:
			version = (data[pos + 1] >> 3) & 3
			layer = (data[pos + 1] >> 1) & 3
			bitrate = data[pos + 2] >> 4
			rate = (data[pos + 2] >> 2) & 3
			valid = version != 1 and layer != 0 and 0 < bitrate < 15 and rate != 3
		if valid:
			hits += 1
			if hits >= 2:
				return True
	return False

def _mpeg_ts_has_audio(data):
	"""True/False fuer MPEG-TS, None wenn die Daten kein MPEG-TS sind."""
	sync = next((offset for offset in range(min(188, len(data)))
		if all(pos < len(data) and data[pos] == 0x47
			for pos in (offset, offset + 188, offset + 376, offset + 564))), None)
	if sync is None:
		return None
	packets, audio_pids = _ts_audio_pids(data, sync)
	if not audio_pids:
		return False
	payloads = {pid: bytearray() for pid in audio_pids}
	for packet in packets:
		pid = ((packet[1] & 0x1F) << 8) | packet[2]
		if pid not in payloads:
			continue
		payload, _ = _ts_payload(packet)
		if payload:
			payloads[pid].extend(payload)
	return any(_valid_audio_frame(bytes(payloads[pid]), stream_type)
		for pid, stream_type in audio_pids.items())

def _read_probe(response, limit=TS_AUDIO_PROBE_BYTES):
	data = bytearray()
	for chunk in response.iter_content(16384):
		if chunk:
			data.extend(chunk)
		if len(data) >= limit:
			break
	return bytes(data[:limit])

def test_m3u8(url, headers=None, verify=True):
	headers = headers or {}
	response = None
	try:
		response = request("GET", url, headers=headers, timeout=10, stream=True, retries=0, verify=verify)
		response.raise_for_status()
		is_hls = "m3u8" in url.lower() or "/hls/" in url.lower() or "mpegurl" in response.headers.get("Content-Type", "").lower()
		if getSetting("live_m3u8_test") != "true":
			return True
		if not is_hls:
			probe = _read_probe(response)
			has_audio = _mpeg_ts_has_audio(probe)
			if has_audio is False:
				raise ValueError(L(30522))
			return True

		playlist_url = url
		for level in range(3):
			text = response.text
			response.close()
			response = None
			if "#EXTM3U" not in text[:1024]:
				raise ValueError(L(30523))
			entries = [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
			if not entries:
				raise ValueError(L(30524))
			target = urljoin(playlist_url, entries[0])
			if ("#EXT-X-STREAM-INF" in text or ".m3u8" in target.lower()) and level < 2:
				playlist_url = target
				response = request("GET", target, headers=headers, timeout=10, stream=True, retries=0, verify=verify)
				response.raise_for_status()
				continue

			segment_headers = dict(headers)
			segment_headers["Range"] = "bytes=0-%s" % (TS_AUDIO_PROBE_BYTES - 1)
			response = request("GET", target, headers=segment_headers, timeout=10, stream=True, retries=0, verify=verify)
			response.raise_for_status()
			probe = _read_probe(response)
			if not probe:
				raise ValueError(L(30525))
			has_audio = _mpeg_ts_has_audio(probe)
			if has_audio is False:
				raise ValueError(L(30526))
			return True
	except Exception as exc:
		log(L(30727) % exc)
		return False
	finally:
		if response is not None:
			response.close()

def _header_string(headers):
	"""Header als "Name=Wert&..." fuer Kodi; Werte URL-kodiert, damit Cookies mit & oder = heil bleiben."""
	if not isinstance(headers, dict) or not headers:
		return None
	return "&".join("%s=%s" % (k, quote_plus(str(v))) for k, v in headers.items())

def _resolve_stalker(link, channel, source):
	from vavoo.stalker import StalkerPortal
	try:
		stream, headers = StalkerPortal(get_cache_or_setting("stalkerurl"), get_cache_or_setting("mac")).get_tv_stream_url(link)
		if stream and test_m3u8(stream, headers):
			log("function resolve_link Status: OK")
			if getSetting("stalker_ts_hls_proxy") != "false" and is_mpeg_ts_url(stream):
				from vavoo.live_proxy import get_stalker_proxy_url
				return get_stalker_proxy_url(stream, headers, link), None
			return stream, _header_string(headers)
	except Exception as exc:
		log(L(30515) % (channel, source, exc))
	log(L(30514) % (channel, source))
	return None, None

def resolve_link(link):
	source = get_stream_source(link)
	channel = link.get("name", "?") if isinstance(link, dict) else str(link)
	if isinstance(link, dict):
		if link.get("source") == "lite":
			from vavoo.linear_lite import resolve_lite_stream
			try:
				stream_url, headers = resolve_lite_stream(link)
				if not stream_url:
					log(L(30517) % (channel, source))
					return None, None
				if test_m3u8(stream_url, headers=dict(parse_qsl(headers)) if headers else None):
					log(L(30518) % (channel, source))
					return stream_url, headers
				log(L(30516) % (channel, source))
			except Exception as exc:
				log(L(30519) % (channel, source, exc))
			return None, None
		return _resolve_stalker(link, channel, source)
	elif not is_vavoo_live_link(link):
		return _resolve_stalker(link, channel, source)
	else:
		try:
			streamurl, hdrs = resolve_vavoo_live(link, timeout=10, retries=1)
			if streamurl and test_m3u8(streamurl, headers=hdrs, verify=False):
				log("function resolve_link Status: OK")
				return streamurl, _header_string(hdrs)
		except Exception as exc:
			log(L(30515) % (channel, source, exc))
		log(L(30514) % (channel, source))
		return None, None

def get_stalker_channels(genres=False):
	from vavoo.stalker import StalkerPortal, get_genres, get_stalker_groups, new_mac, complete_stalker_groups
	cacheOk, chan = get_cache("sta_channels")
	if not cacheOk:
		url, mac = get_cache_or_setting("stalkerurl"), get_cache_or_setting("mac")
		if not url or not mac:
			dialog.notification('VAVOO.TO', L(30160), xbmcgui.NOTIFICATION_ERROR, 2000)
			setSetting("stalker", "false")
			return {}
		portal = StalkerPortal(url, mac)
		check = portal.check()
		if check == "IP BLOCKED":
			dialog.notification('VAVOO.TO', L(30161), xbmcgui.NOTIFICATION_ERROR, 2000)
			setSetting("stalker", "false")
			return {}
		if check != True:
			m = new_mac(True)
			if m == False:
				dialog.notification('VAVOO.TO', L(30162), xbmcgui.NOTIFICATION_ERROR, 2000)
				setSetting("stalker", "false")
				return {}
		cacheOk, chan = get_cache("sta_channels")
		if not cacheOk: return {}
	# Gruppen erst NACH der Portal-Pruefung lesen, damit sta_genres aktuell ist
	# und eine veraltete Auswahl verworfen und neu abgefragt wird.
	if genres == False: genres = get_stalker_groups()
	elif not genres: genres = get_genres()
	chan = complete_stalker_groups(chan, genres)
	genre_set = {str(g) for g in (genres or [])}
	sta_channels = {}
	for item in chan:
		if str(item.get("tv_genre_id")) not in genre_set: continue
		name = item["name"].upper()
		if any(ele in name for ele in ["***", "###", "---"]): continue
		name = filterout(name).strip()
		if not name or not name.strip("])"): continue
		if name not in sta_channels: sta_channels[name] = []
		channel = {
			"cmd": item["cmd"],
			"use_http_tmp_link": item.get("use_http_tmp_link", 0),
			"use_load_balancing": item.get("use_load_balancing", 0),
			"source": "stalker"
		}
		if channel not in sta_channels[name]:
			sta_channels[name].append(channel)
	return sta_channels
def getchannels(type=None, group=None):
	use_stalker = getSetting("stalker") == "true" and (type is None or type == "stalker")
	use_vavoo = getSetting("vavoo") == "true" and (type is None or type == "vavoo")
	use_lite = getSetting("lite") == "true" and (type is None or type == "lite")

	sta_channels = {}
	if use_stalker:
		sta_channels = get_stalker_channels() if group is None else get_stalker_channels([group])

	vav_channels = {}
	if use_vavoo:
		from vavoo.vavoo_tv import get_vav_channels
		vav_channels = get_vav_channels() if group is None else get_vav_channels([group])

	lite_channels = {}
	if use_lite:
		from vavoo.linear_lite import get_lite_channels
		lite_channels = get_lite_channels()

	sta_channels = sta_channels if isinstance(sta_channels, dict) else {}
	vav_channels = vav_channels if isinstance(vav_channels, dict) else {}
	lite_channels = lite_channels if isinstance(lite_channels, dict) else {}

	priority_setting = getSetting("live_priority") or "0"
	priority_order = {
		"0": ["vavoo", "stalker", "lite"],
		"1": ["lite", "vavoo", "stalker"],
		"2": ["stalker", "vavoo", "lite"],
		"3": ["lite", "stalker", "vavoo"],
		"4": ["vavoo", "lite", "stalker"],
		"5": ["stalker", "lite", "vavoo"],
	}.get(priority_setting, ["vavoo", "stalker", "lite"])

	source_map = {
		"vavoo": vav_channels,
		"stalker": sta_channels,
		"lite": lite_channels,
	}

	all_names = set(sta_channels.keys()) | set(vav_channels.keys()) | set(lite_channels.keys())
	allchannels = {}
	for name in sorted(all_names):
		streams = []
		for src in priority_order:
			ch_dict = source_map.get(src, {})
			if name in ch_dict:
				for item in ch_dict[name]:
					if item not in streams:
						streams.append(item)
		if streams:
			allchannels[name] = streams

	return allchannels

def _int_setting(key, default):
	try:
		return int(getSetting(key))
	except (TypeError, ValueError):
		return default

def handle_wait(kanal):
	progress.create(L(30163), L(30164) % kanal)
	time_to_wait = max(0, _int_setting("count", 5)) + 1
	for secs in range(1, time_to_wait):
		secs_left = time_to_wait - secs
		progress.update(int(secs / time_to_wait * 100), L(30165) % (kanal, secs_left))
		monitor.waitForAbort(1)
		if (progress.iscanceled()):
			progress.close()
			return False
	progress.close()
	return True

def is_mpeg_ts_url(url):
	"""Erkennt explizite MPEG-TS-Links, insbesondere Stalker play/live.php URLs."""
	try:
		parsed = urlsplit(str(url).split("|", 1)[0])
		path = parsed.path.lower()
		query = dict(parse_qsl(parsed.query, keep_blank_values=True))
		extension = str(query.get("extension", "")).lower().lstrip(".")
		return path.endswith((".ts", ".mpegts")) or extension in ("ts", "mpegts")
	except Exception:
		return False

def livePlay(name, type=None, group=None, retry='0', idx=None):
	try:
		retry = max(0, int(retry))
	except (TypeError, ValueError):
		retry = 0
	is_retry = retry > 0
	try:
		m = getchannels(type, group).get(name)
	except Exception:
		log(L(30527) % format_exc())
		m = None
	if not m:
		# waehrend eines Auto-Retry keinen Dialog aufpoppen lassen
		resolve_failed()
		if not is_retry:
			showFailedNotification()
		return
	n = len(m)
	try:
		retry_setting = max(0, int(getSetting("live_retry_count")))
	except (TypeError, ValueError):
		retry_setting = 3
	# mindestens jede Quelle einmal durchprobieren
	max_retries = max(retry_setting, n)

	# Startindex: bei Auto-Retry explizit uebergeben, sonst 0
	i = 0
	if idx is not None:
		try:
			i = int(idx) % n
		except (TypeError, ValueError):
			i = 0

	# Quellenauswahl-UI nur beim ersten Versuch, nie waehrend eines Auto-Retry
	if n > 1 and not is_retry:
		mode = getSetting("auto")
		if mode == "0":
			cacheOk, last = get_cache("last")
			if cacheOk and isinstance(last, dict) and last.get("idn") == name:
				i = (last.get("num", -1) + 1) % n
		elif mode == "1":
			if not handle_wait(name):  # Dialog aufrufen
				sel = selectDialog(["STREAM %s (%s)" % (x, get_stream_source(m[x - 1])) for x in range(1, n + 1)])
				if sel < 0: return resolve_failed()
				i = sel
		else:
			sel = selectDialog(["STREAM %s (%s)" % (x, get_stream_source(m[x - 1])) for x in range(1, n + 1)])
			if sel < 0: return resolve_failed()
			i = sel
	log(L(30520) % (name, i + 1, n, get_stream_source(m[i]), " (Auto-Retry)" if is_retry else ""))
	# Ab hier gilt dieser Sender als aktuelle Live-Sitzung; ein noch laufender
	# Waechter eines vorherigen Senders sieht die neue Kennung und gibt auf.
	session = uuid.uuid4().hex
	home.setProperty(_LIVE_SESSION_PROPERTY, session)

	# Quelle(n) aufloesen, bei Fehlschlag zur naechsten wandern
	url = headers = None
	for _ in range(n):
		url, headers = resolve_link(m[i])
		if url: break
		log(L(30521) % (name, i + 1, n, get_stream_source(m[i])))
		i = (i + 1) % n
	if not url:
		resolve_failed()
		showFailedNotification(L(30166))
		return

	# nur bei nutzer-initiiertem Start merken, nicht bei jedem Failover-Hop
	if not is_retry:
		set_cache("last", {"idn": name, "num": i}, 2)
	url_is_proxy = "127.0.0.1" in url
	want_retry = getSetting("live_auto_retry") == "true"

	live_player = None
	# Monitor-Schleife haelt zusaetzlich den Plugin-Prozess (und damit den lokalen
	# HLS-Proxy-Thread) am Leben, solange die Wiedergabe laeuft.
	# Bei mehreren Quellen braucht auch der Wechsel per OSD-Taste den Waechter.
	if want_retry or url_is_proxy or n > 1:
		from vavoo.player import LivePlayer
		live_player = LivePlayer()
	o, url = _live_listitem(name, url, headers, i, n, get_stream_source(m[i]))
	log(L(30728) % url.split("|", 1)[0])
	set_resolved(o)
	if not live_player:
		return
	_watch_live(live_player, name, m, i, n, retry, max_retries, want_retry, session, url)


# inputstream.ffmpegdirect liest Optionen nur aus dem URL-Teil hinter "|"
# (FFmpegStream::GetFFMpegOptionsFromInput): diese Namen als ffmpeg-Option,
# User-Agent/Cookie(s) und eine feste Liste Standard-Header als Header. Andere
# Namen verwirft es, ausser sie beginnen mit "!". ListItem-Properties ausserhalb
# seiner listitemprops (z.B. stream_opts) reicht Kodi gar nicht erst durch.
_FFDIRECT_OPTIONS = frozenset((
	"seekable", "reconnect", "reconnect_at_eof", "reconnect_streamed", "reconnect_delay_max",
	"icy", "icy_metadata_headers", "icy_metadata_packet", "cenc_decryption_key",
	"user-agent", "cookie", "cookies"))
_FFDIRECT_HEADERS = frozenset((
	"accept", "accept-language", "accept-datetime", "authorization", "cache-control", "connection",
	"content-md5", "date", "expect", "forwarded", "from", "if-match", "if-modified-since",
	"if-none-match", "if-range", "if-unmodified-since", "max-forwards", "origin", "pragma", "range",
	"referer", "te", "upgrade", "via", "warning", "x-requested-with", "dnt", "x-forwarded-for",
	"x-forwarded-host", "x-forwarded-proto", "front-end-https", "x-http-method-override",
	"x-att-deviceid", "x-wap-profile", "x-uidh", "x-csrf-token", "x-request-id", "x-correlation-id"))
# Wirkt nur bei Direkt-Streams; der lokale Proxy faengt Abbrueche selbst ab.
_FFDIRECT_RECONNECT = "reconnect=1&reconnect_streamed=1&reconnect_delay_max=2"
# Nur bei direktem MPEG-TS: auch nach einem regulaeren Ende der Server-Antwort neu
# verbinden. Bei HLS endet jedes Segment regulaer, dort bleibt es weg.
_FFDIRECT_RECONNECT_AT_EOF = "reconnect_at_eof=1"


def _ffdirect_url_options(headers, direct, mpeg_ts=False):
	"""Header-String "Name=Wert&..." fuer ffmpegdirect aufbereiten.

	Unbekannte Header-Namen bekommen ein "!", damit ffmpegdirect sie sendet.
	Die Werte bleiben unveraendert (bereits so kodiert, wie Kodi sie erwartet).
	"""
	parts = []
	for part in (headers or "").split("&"):
		if not part:
			continue
		key, sep, value = part.partition("=")
		low = key.lower()
		if key and not key.startswith("!") and low not in _FFDIRECT_OPTIONS and low not in _FFDIRECT_HEADERS:
			key = "!" + key
		parts.append(key + sep + value)
	if direct:
		parts.append(_FFDIRECT_RECONNECT)
		if mpeg_ts:
			parts.append(_FFDIRECT_RECONNECT_AT_EOF)
	return "&".join(parts)


def _live_listitem(name, url, headers, i, n, src):
	"""ListItem fuer eine aufgeloeste Live-Quelle; liefert (ListItem, Pfad)."""
	# Titel/Plot NACH der Aufloesung -> zeigt die tatsaechlich verwendete Quelle
	title = "%s (%s/%s %s)" % (name, i + 1, n, src) if n > 1 else ("%s (%s)" % (name, src) if src else name)
	plot_title = L(30176) % (name, i + 1, n, src) if n > 1 else ("[B]%s[/B] (%s)" % (name, src) if src else "[B]%s[/B]" % name)
	o = ListItem(name)
	# Live-TV laeuft ueber inputstream.ffmpegdirect, immer im Timeshift-Modus:
	# Ohne ihn bleibt bei direktem MPEG-TS die Abspielzeit (getTime) stehen.
	# MPEG-TS ist kein Manifest-Stream und bekommt daher kein manifest_type.
	is_mpeg_ts = is_mpeg_ts_url(url)
	o.setProperty('inputstream', 'inputstream.ffmpegdirect')
	o.setProperty('inputstream.ffmpegdirect.is_realtime_stream', 'true')
	o.setProperty('inputstream.ffmpegdirect.open_mode', 'ffmpeg')
	o.setProperty('inputstream.ffmpegdirect.stream_mode', 'timeshift')
	if is_mpeg_ts:
		o.setMimeType('video/mp2t')
	else:
		o.setMimeType('application/x-mpegURL')
		o.setProperty('inputstream.ffmpegdirect.manifest_type', 'hls')
	options = _ffdirect_url_options(headers, direct="127.0.0.1" not in url, mpeg_ts=is_mpeg_ts)
	if options:
		url += "|" + options
	o.setPath(url)
	o.setProperty("IsPlayable", "true")
	info_tag = ListItemInfoTag(o, 'video')
	info_tag.set_info({"title": title, "plot": plot_title})
	return o, url


def _resolve_cancelable(link, check):
	"""resolve_link in einem Thread, damit Abbrechen sofort greift.

	Liefert (Grund, url, headers); Grund ist None oder das Ergebnis von check().
	Ein abgebrochener Thread laeuft still zu Ende, sein Ergebnis wird verworfen.
	"""
	box = {}
	def run():
		try:
			box["result"] = resolve_link(link)
		except Exception:
			log(format_exc())
	worker = threading.Thread(target=run, daemon=True)
	worker.start()
	while worker.is_alive():
		if monitor.waitForAbort(0.1):
			return "abort", None, None
		reason = check()
		if reason:
			return reason, None, None
	result = box.get("result")
	url, headers = result if isinstance(result, tuple) and len(result) == 2 else (None, None)
	return None, url, headers


def _close_proxy_session(url):
	"""Lokale Proxy-Session der Quelle beenden, damit Kodi den Player sofort schliesst.

	Haengt ffmpeg in einer Proxy-Anfrage, wartet Kodi beim Stoppen auf sie. Der
	Proxy laeuft in diesem Prozess; ist er nicht geladen, gibt es nichts zu tun.
	"""
	proxy = sys.modules.get("vavoo.live_proxy")
	if proxy is None or "127.0.0.1" not in str(url):
		return
	try:
		proxy.close_session(proxy.session_id_from_url(url))
	except Exception:
		log(format_exc())


def _watch_live(live_player, name, m, i, n, attempt, max_retries, want_retry, session, url=None):
	"""Wiedergabe ueberwachen und bei Abriss im Vordergrund die Quelle wechseln.

	Der Wechsel laeuft in diesem Prozess mit einem Fortschrittsdialog.
	"Abbrechen" dort, Stopp im Player oder ein anderer Sender beenden die
	Ueberwachung vollstaendig; es laeuft nichts im Hintergrund weiter.
	url: Pfad der gerade gespielten Quelle (fuer das Beenden ihrer Proxy-Session).
	"""
	# Stillstand / kein Bild nach eingestellter Zeit (Standard 0,5s / 12s) -> Abriss, naechste Quelle.
	# Fehler/Ende ohne je gelaufenes Bild = Fehlstart; Stopp durch den Nutzer nie.
	def _secs(key, default, minimum=2):
		try:
			return max(minimum, int(getSetting(key)))
		except (TypeError, ValueError):
			return default
	stall_seconds = _secs("live_stall_ms", 500, 400) / 1000.0
	startup_seconds = _secs("live_startup_seconds", 12)
	state = {"dlg": None, "url": url}

	def close_dialog():
		dlg, state["dlg"] = state["dlg"], None
		if dlg is not None:
			try:
				dlg.close()
			except Exception:
				pass

	def show_dialog(text):
		percent = int(min(100, attempt * 100 / max(1, max_retries)))
		if state["dlg"] is None:
			dlg = DialogProgress()
			dlg.create(L(30167), text)
			state["dlg"] = dlg
		state["dlg"].update(percent, text)

	def check():
		if home.getProperty(_LIVE_SESSION_PROPERTY) != session:
			return "replaced"
		dlg = state["dlg"]
		if dlg is not None and dlg.iscanceled():
			return "cancelled"
		return None

	def check_playback():
		# Nur waehrend der Wiedergabe: Befehl der OSD-Tasten abholen.
		reason = check()
		if reason:
			return reason
		command = home.getProperty(_LIVE_COMMAND_PROPERTY)
		if command:
			home.clearProperty(_LIVE_COMMAND_PROPERTY)
			if command in steps:
				return command
		return None

	steps = {"next": 1, "prev": -1}
	reasons = {"stalled": L(30168), "ended": L(30169), "startup_failed": L(30170)}
	home.clearProperty(_LIVE_COMMAND_PROPERTY)
	home.setProperty(_LIVE_ACTIVE_PROPERTY, session)
	try:
		while True:
			# Waehrend die naechste Quelle startet, bleibt der Dialog offen und kann
			# abgebrochen werden; beim ersten Bild schliesst er sich.
			result = live_player.wait_for_failure(
				stall_seconds=stall_seconds, startup_seconds=startup_seconds,
				check=check_playback, on_started=close_dialog)
			manual = result in steps
			if result == "cancelled":
				log(L(30729) % name)
				close_dialog()
				_close_proxy_session(state["url"])
				live_player.stop_and_settle()
				return
			if not manual and result not in reasons:
				# "stopped" / "replaced" / "abort" -> Nutzer hat beendet oder gewechselt.
				# Proxy-Session freigeben, damit Kodi den alten Stream sofort schliesst.
				log(L(30528) % result)
				_close_proxy_session(state["url"])
				return
			if live_player.user_stop_pending(0.2):
				log(L(30529) % (name, result))
				_close_proxy_session(state["url"])
				return
			if (not manual and not want_retry and result != "ended" and live_player.isPlaying()
					and not (live_player.ended or live_player.error)):
				# Ohne Auto-Retry nur haengen lassen und fuer die OSD-Tasten weiter wachen.
				continue
			if not manual and not (want_retry and attempt < max_retries):
				log(L(30730) % result)
				close_dialog()
				_close_proxy_session(state["url"])
				if want_retry:
					dialog.notification("VAVOO.TO", L(30175), xbmcgui.NOTIFICATION_WARNING, 3000)
				return

			# Zustand vor dem Trennen der Proxy-Session merken: das 410/shutdown kann
			# ffmpeg sofort beenden, bevor onPlayBackEnded in Python ankommt.
			was_active = live_player.isPlaying() or live_player.ended or live_player.error
			_close_proxy_session(state["url"])
			if manual:
				# Wunsch des Nutzers, kein Fehlversuch: Zaehler beginnt neu.
				attempt = 0
				step = steps[result]
				failed = L(30213)
				show_dialog(failed)
			else:
				attempt += 1
				step = 1
				failed = L(30171) % (i + 1, n, get_stream_source(m[i]), reasons[result])
				show_dialog(L(30172) % failed)
			# Das Oeffnen des Dialogs wartet, bis Kodi einen laufenden Stopp fertig
			# geschlossen hat; erst danach kommt dessen Event an. Das Stillstand-Urteil
			# kann waehrend dieser Blockade gefallen sein -> hier erneut pruefen.
			if live_player.user_stop_pending(0.5) or not (manual or was_active):
				log(L(30530) % (name, result))
				close_dialog()
				return
			settled = live_player.stop_and_settle()

			def check_switch():
				reason = check()
				if reason:
					return reason
				# Eigener Stream ist gestoppt; spielt trotzdem etwas, hat der Nutzer
				# etwas anderes gestartet.
				if settled and live_player.isPlaying():
					return "replaced"
				return None

			url = headers = None
			for _ in range(n):
				i = (i + step) % n
				src = get_stream_source(m[i])
				log(L(30531) % (result, i + 1, n, src, attempt, max_retries))
				show_dialog(L(30174) % (failed, i + 1, n, src))
				reason, url, headers = _resolve_cancelable(m[i], check_switch)
				if reason:
					log(L(30731) % (name, reason))
					return
				if url:
					break
				log(L(30521) % (name, i + 1, n, src))
			if not url:
				close_dialog()
				showFailedNotification(L(30166))
				return

			o, play_url = _live_listitem(name, url, headers, i, n, src)
			reason = check_switch()
			if reason:
				log(L(30731) % (name, reason))
				return
			show_dialog(L(30173) % (failed, i + 1, n, src))
			live_player.reset()
			log(L(30728) % play_url.split("|", 1)[0])
			state["url"] = play_url
			home.clearProperty(_LIVE_COMMAND_PROPERTY)
			live_player.play(play_url, o)
	except Exception:
		log(L(30732) % (name, format_exc()))
	finally:
		close_dialog()
		if home.getProperty(_LIVE_ACTIVE_PROPERTY) == session:
			home.clearProperty(_LIVE_ACTIVE_PROPERTY)
			home.clearProperty(_LIVE_COMMAND_PROPERTY)

def az_letter(name):
	"""Gruppe in der A-Z-Liste: Anfangsbuchstabe, sonst "#"."""
	return name[:1].upper() if name[:1].isalpha() else "#"

def _favorites():
	try: lines = json.loads(getSetting("favs"))
	except (TypeError, ValueError):
		return []
	return lines if isinstance(lines, list) else []

def _channel_item(name, count, favorite, param, fav_list=False):
	title = name if getSetting("stream_count") == "false" or count <= 1 else "%s  (%s)" % (name, count)
	o = ListItem(name)
	img = "%s.png" % name.replace(" ", "").lower()
	iconimage = "https://michaz1988.github.io/logos/%s" % img if img in chanicons else "DefaultTVShows.png"
	o.setArt({"icon": iconimage, "thumb": iconimage, "poster": iconimage})
	if favorite:
		plot = L(30152) if fav_list else L(30153)
		cm = [(L(30158), "RunPlugin(%s)" % url_for({"action": "delTvFavorit", "name": name}))]
	else:
		plot = ""
		cm = [(L(30159), "RunPlugin(%s)" % url_for({"action": "addTvFavorit", "name": name}))]
	cm.append((L(30150), "RunPlugin(%s)" % url_for({"action": "settings"})))
	o.addContextMenuItems(cm)
	ListItemInfoTag(o, 'video').set_info({"title": title, "plot": plot})
	o.setProperty("IsPlayable", "true")
	add(param, o)

# edit kasi
def channels(items=None, type=None, group=None, letter=None):
	lines = _favorites()
	# items: alte A-Z-Links mit der Senderliste in der URL
	results = json.loads(items) if items else getchannels(type, group)
	for name in results:
		if letter and az_letter(name) != letter: continue
		param = {"name": name, "type": type, "group": group} if type else {"name": name}
		_channel_item(name, len(results[name]), name in lines, param)
	sort_method()
	end()

def favchannels():
	lines = _favorites()
	for name in getchannels():
		if name in lines:
			_channel_item(name, 1, True, {"name": name}, fav_list=True)
	sort_method()
	end()

def change_favorit(name, delete=False):
	lines = _favorites()
	if delete:
		if name in lines:
			lines.remove(name)
	else:
		if name not in lines:
			lines.append(name)
	setSetting("favs", json.dumps(lines))
	if len(lines) == 0: execute("Action(ParentDir)")
	else: execute("Container.Refresh")
