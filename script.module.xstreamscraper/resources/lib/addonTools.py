# -*- coding: utf-8 -*-
import hashlib, os, xbmc, xbmcaddon, xbmcvfs
from xml.sax.saxutils import escape

XSTREAM_ID = "plugin.video.xstream"

def md5(fname):
	hash_md5 = hashlib.md5()
	with open(fname, "rb") as f:
		for chunk in iter(lambda: f.read(4096), b""):
			hash_md5.update(chunk)
	return hash_md5.hexdigest()

def setup_tmdb_helper():
	helper = xbmcaddon.Addon("plugin.video.themoviedb.helper")
	helper.setSetting("players_url", "https://michaz1988.github.io/players.zip")
	xbmc.executebuiltin('RunScript(plugin.video.themoviedb.helper, update_players)')
	helper.setSetting("default_player_movies", "xstream.json play_movie")
	helper.setSetting("default_player_episodes", "xstream.json play_episode")

def xstream_files():
	"""settings.xml und deutsche strings.po von xStream: daraus kommen die Seiten, ihre Vorgaben und Namen."""
	base = xbmcvfs.translatePath(xbmcaddon.Addon(XSTREAM_ID).getAddonInfo("path"))
	return (os.path.join(base, "resources", "settings.xml"),
		os.path.join(base, "resources", "language", "resource.language.de_de", "strings.po"))

def xstream_sites():
	"""Alle Seiten aus der settings.xml von xStream als Liste von (id, Name, Vorgabe der globalen Suche)."""
	import xml.etree.ElementTree as ET
	xml_file, _ = xstream_files()
	xstream = xbmcaddon.Addon(XSTREAM_ID)
	sites = []
	for group in ET.parse(xml_file).getroot().iter("group"):
		site = group.get("id")
		settings = {s.get("id"): s for s in group.iter("setting")}
		# Nur Gruppen mit eigenem Seitenschalter sind Seiten (nicht Hoster, Netzwerk, TMDb ...); vod-Seiten bleiben aussen vor.
		if "plugin_" + site not in settings or site.startswith("vod"): continue
		switch = settings.get("global_search_" + site, settings["plugin_" + site])
		default = (switch.findtext("default") or "true").strip().lower()
		label = xstream.getLocalizedString(int(group.get("label"))) if (group.get("label") or "").isdigit() else site
		sites.append((site, label or site, default))
	return sites

def repair(force=False):
	addon = xbmcaddon.Addon()
	firststart = False
	settingsxml = os.path.join(xbmcvfs.translatePath(addon.getAddonInfo("path")), "resources", "settings.xml")
	profilepath = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
	if not os.path.exists(profilepath): os.makedirs(profilepath)
	xstreamsettings, xstreampo = xstream_files()
	if not os.path.exists(xstreamsettings):
		xbmc.log("[xStream Scraper] settings.xml von xStream nicht gefunden: %s" % xstreamsettings, xbmc.LOGINFO)
		return False
	# Stand von xStream (Seiten und Namen) beim letzten Erzeugen der Einstellungen.
	state = os.path.join(profilepath, "xstream_state")
	current = md5(xstreamsettings) + (md5(xstreampo) if os.path.exists(xstreampo) else "")
	if not os.path.exists(state) or not os.path.exists(settingsxml):
		firststart = True
	if firststart or open(state).read() != current:
		new_xml = [
			'<settings>',
			' <category label="30001">',
			'  <setting label="30010" type="action" action="RunPlugin(plugin://script.module.xstreamscraper/?action=true)"/>',
			' </category>',
			' <category label="30002">',
			'  <setting default="1" id="stream_select" label="30011" type="enum" lvalues="30012|30013"/>',
			'  <setting default="true" id="auto_try_next_stream" type="bool" subsetting="true" visible="eq(-1,0)" label="30014"/>',
			'  <setting default="false" id="progress_background" type="bool" label="30015"/>',
			' </category>',
			' <category label="30003">',
			'  <setting default="true" id="vavoo" label="30016" type="bool"/>',
			' </category>',
			' <category label="30004">']
		for site, name, default in xstream_sites():
			new_xml.append('  <setting default="%s" id="%s" label="%s" type="bool"/>' % (default, site, escape(name, {'"': "&quot;"})))
		new_xml.append(' </category>')
		new_xml.append('</settings>')
		with open(settingsxml, 'w', encoding='utf-8') as f: f.write('\n'.join(new_xml))
		with open(state, "w") as f: f.write(current)
	if firststart or force:
		setup_tmdb_helper()
	return True
