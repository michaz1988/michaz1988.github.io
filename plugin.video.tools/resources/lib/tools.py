# -*- coding: utf-8 -*-
from contextlib import closing
import json
import os
import re
import shutil
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
import routing
import xbmc
import xbmcaddon
from xbmcgui import Dialog, DialogProgress, ListItem, NOTIFICATION_INFO
from xbmcplugin import addDirectoryItem as add
from xbmcplugin import endOfDirectory as end
from xbmcvfs import translatePath

from resources.lib.strings import L

plugin = routing.Plugin()

guisettings = {
	"lookandfeel.skin": 'skin.mimic.lr',
	"services.webserverpassword": 'kodi',
	"locale.language": 'resource.language.de_de',
	"locale.keyboardlayouts": ['German QWERTZ'],
	"locale.activekeyboardlayout": 'German QWERTZ',
	"locale.country": 'Deutschland',
	"filelists.showparentdiritems": False,
	"filelists.ignorethewhensorting": False,
	"filelists.showhidden": True,
	"filelists.allowfiledeletion": True,
	"myvideos.selectaction": 2,
	"epg.epgupdate": 120,
	"epg.futuredaystodisplay": 2,
	"myvideos.usetags": True,
	"myvideos.stackvideos": True,
	"videolibrary.groupmoviesets": True,
	"videolibrary.showemptytvshows": False,
	"videolibrary.tvshowsselectfirstunwatcheditem": 2,
	"videoplayer.autoplaynextitem": [1, 2],
	"videoplayer.seeksteps": [-180, -60, -30, -10, 10, 30, 60, 180],
	"videoplayer.adjustrefreshrate": 2,
	"videoplayer.usedisplayasclock": False,
	"videoplayer.teletextenabled": False,
	"locale.audiolanguage": 'default',
	"videoplayer.preferdefaultflag": False,
	"locale.subtitlelanguage": 'forced_only',
	"subtitles.languages": ['German'],
	"subtitles.downloadfirst": True,
	"subtitles.tv": 'service.subtitles.opensubtitles-com',
	"subtitles.movie": 'service.subtitles.opensubtitles-com',
	"pvrmanager.usebackendchannelnumbers": True,
	"pvrmanager.preselectplayingchannel": True,
	"pvrplayback.confirmchannelswitch": False,
	"pvrplayback.signalquality": False,
	"pvrplayback.enableradiords": False,
	"services.webserver": True,
	"services.esallinterfaces": True,
	"audiooutput.streamsilence": 1,
	"audiooutput.streamnoise": True,
	"audiooutput.guisoundmode": 0,
	"audiooutput.guisoundvolume": 100,
	"powermanagement.shutdowntime": 30,
	"addons.unknownsources": True,
	"system.playlistspath": 'special://profile/playlists/',
	"addons.updatemode": 1,
}

pvrsettings ={
	"m3uUrl": "https://michaz1988.github.io/tv.m3u",
	"m3uCache": "false",
	"epgUrl": "https://bit.ly/michazguidegz",
	"epgCache": "false",
	"useInputstreamAdaptiveforHls": "true"}

def _set_pvr_settings():
	settings_dir = translatePath('special://profile/addon_data/pvr.iptvsimple')
	instance_files = sorted(
		os.path.join(settings_dir, name)
		for name in os.listdir(settings_dir)
		if name.startswith('instance-settings-') and name.endswith('.xml')
	) if os.path.isdir(settings_dir) else []

	if not instance_files:
		addon = xbmcaddon.Addon('pvr.iptvsimple')
		for key, value in pvrsettings.items():
			addon.setSetting(key, value)
		return True

	updated = False
	for settings_file in instance_files:
		tree = ET.parse(settings_file)
		root = tree.getroot()
		enabled = root.find("./setting[@id='kodi_addon_instance_enabled']")
		if enabled is not None and enabled.text == 'false':
			continue
		items = {item.get('id'): item for item in root.findall('setting')}
		for key, value in pvrsettings.items():
			item = items.get(key)
			if item is None:
				item = ET.SubElement(root, 'setting', {'id': key})
			item.attrib.pop('default', None)
			item.text = value
		temporary_file = settings_file + '.tmp'
		tree.write(temporary_file, encoding='utf-8', xml_declaration=True)
		os.replace(temporary_file, settings_file)
		updated = True
	return updated

def _remove_path(path):
	if os.path.isdir(path) and not os.path.islink(path):
		shutil.rmtree(path)
	elif os.path.lexists(path):
		os.remove(path)

def _archive_destination(archive_name):
	if xbmc.getCondVisibility('System.Platform.Android'):
		return os.path.join('/storage/emulated/0/Download', archive_name)
	profile_path = translatePath(xbmcaddon.Addon().getAddonInfo('profile'))
	return os.path.join(profile_path, archive_name)

def _shutdown_kodi():
	xbmc.executebuiltin('Dialog.Close(all,true)')
	Dialog().notification('TOOLS', L(30170), NOTIFICATION_INFO, 2000, False)
	time.sleep(2)
	os._exit(1)

def _extract_backup(archive_path, destination_path):
	allowed_roots = {'addons', 'userdata'}
	destination_root = os.path.abspath(destination_path)
	with zipfile.ZipFile(archive_path, 'r') as archive:
		members = archive.infolist()
		found_roots = set()
		for member in members:
			name = member.filename.replace('\\', '/')
			normalized = os.path.normpath(name)
			root = normalized.split(os.sep, 1)[0]
			target = os.path.abspath(os.path.join(destination_root, normalized))
			mode = (member.external_attr >> 16) & 0o170000
			if (
				name.startswith('/')
				or '..' in name.split('/')
				or '\\' in member.filename
				or (normalized in allowed_roots and not member.is_dir())
				or os.path.commonpath((destination_root, target)) != destination_root
				or root not in allowed_roots
				or mode == 0o120000
			):
				raise ValueError(L(30205) % member.filename)
			found_roots.add(root)
		if found_roots != allowed_roots or not any(
			m.filename.startswith('userdata/') and not m.is_dir() for m in members
		):
			raise ValueError(L(30206))
		for member in members:
			archive.extract(member, destination_path)

def _replace_userdata(source_path, destination_path, protected_path=None):
	destination_path = os.path.normpath(destination_path)
	parent = os.path.dirname(destination_path)
	name = os.path.basename(destination_path)
	marker = '%s.%d.%d' % (os.getpid(), int(time.time() * 1000), time.perf_counter_ns())
	new_path = os.path.join(parent, '.%s.plugin.video.tools.new.%s' % (name, marker))
	old_path = os.path.join(parent, '.%s.plugin.video.tools.old.%s' % (name, marker))
	try:
		shutil.copytree(source_path, new_path)
		if protected_path:
			relative = os.path.relpath(protected_path, destination_path)
			target = os.path.join(new_path, relative)
			os.makedirs(os.path.dirname(target), exist_ok=True)
			if os.path.isdir(target):
				raise ValueError(L(30205) % relative)
			shutil.copy2(protected_path, target)
		os.replace(destination_path, old_path)
		try:
			os.replace(new_path, destination_path)
		except Exception:
			os.replace(old_path, destination_path)
			raise
	except Exception:
		_remove_path(new_path)
		raise
	return old_path

def _clean_previous_userdata(profile_path):
	profile_path = os.path.normpath(profile_path)
	parent = os.path.dirname(profile_path)
	name = os.path.basename(profile_path)
	current_process = '.%d.' % os.getpid()
	prefixes = (
		'.%s.plugin.video.tools.new.' % name,
		'.%s.plugin.video.tools.old.' % name,
	)
	try:
		for entry in os.listdir(parent):
			if entry.startswith(prefixes) and current_process not in entry:
				_remove_path(os.path.join(parent, entry))
	except OSError as error:
		xbmc.log(L(30207) % error, xbmc.LOGDEBUG)

def _clean_python_cache(build_path):
	for root, dirs, files in os.walk(build_path, topdown=False):
		for name in files:
			if name.lower() == '__pyc' or name.lower().endswith('.pyc'):
				os.remove(os.path.join(root, name))
		for name in dirs:
			if name.lower() in ('__pycache__', '__pyc', '__pyc__'):
				shutil.rmtree(os.path.join(root, name))

def _is_addons_db(name):
	version = name[6:-3] if name.startswith('Addons') and name.endswith('.db') else ''
	return version.isdigit() and int(version) >= 33

def _is_official_addon_data(addon_id):
	addon_id = addon_id.lower()
	return (
		addon_id in {
			'plugin.video.tools',
			'plugin.video.youtube',
			'plugin.video.themoviedb.helper',
		}
		or any(name in addon_id for name in (
			'joyn',
			'amazon',
			'extendedinfo',
			'opensubtitles',
			'resolveurl',
			'slyguy',
			'xtream',
			'xship',
			'youtube.dl',
		))
	)

def _clean_official_addon_data(userdata_path):
	addon_data_path = os.path.join(userdata_path, 'addon_data')
	if not os.path.isdir(addon_data_path):
		return
	for addon_id in os.listdir(addon_data_path):
		if _is_official_addon_data(addon_id):
			_remove_path(os.path.join(addon_data_path, addon_id))

def _is_excluded_build_addon(addon_id):
	addon_id = addon_id.lower()
	return (
		addon_id.startswith(('metadata.', 'inputstream.'))
		or addon_id in {
			'plugin.video.tools',
			'pvr.iptvsimple',
			'service.xbmc.versioncheck',
		}
	)

_TEMP_DIRS = {'temp', 'tmp', '.temp', '.tmp', 'temporary'}
_BINARY_EXTENSIONS = {
	'kodi.pvrclient', 'xbmc.pvrclient', 'kodi.inputstream', 'kodi.vfs',
	'kodi.audioencoder', 'kodi.audiodecoder', 'kodi.imagedecoder',
	'kodi.gameclient', 'kodi.peripheral', 'xbmc.player.musicviz',
}
_NATIVE_FILE = re.compile(r'\.(?:so(?:\.\d+)*|dylib|dll|pyd|exe|bundle|xso)$', re.IGNORECASE)


def _platform_specific_addon(path):
	"""Keep portable add-ons even if they depend on a separately installed PVR or inputstream."""
	manifest = os.path.join(path, 'addon.xml')
	try:
		root = ET.parse(manifest).getroot()
	except (OSError, ET.ParseError, LookupError, ValueError) as error:
		# An incomplete installation cannot be verified or installed on the target.
		xbmc.log(L(30253) % (os.path.basename(path), error), xbmc.LOGWARNING)
		return True

	for element in root.iter('platform'):
		platforms = (element.text or '').lower().split()
		if platforms and 'all' not in platforms:
			return True
	for extension in root.findall('extension'):
		if extension.get('point', '').lower() in _BINARY_EXTENSIONS:
			return True
		if any(key.startswith('library_') and value for key, value in extension.items()):
			return True
		if _NATIVE_FILE.search(extension.get('library', '')):
			return True
	for dependency in root.findall('requires/import'):
		if dependency.get('addon', '').lower().startswith('kodi.binary.'):
			return True

	# Python modules may ship a native library without declaring it in addon.xml.
	for _, dirs, files in os.walk(path):
		dirs[:] = [name for name in dirs if name.casefold() not in _TEMP_DIRS]
		if any(_NATIVE_FILE.search(name) for name in files):
			return True
	return False


def _copy_database(source, destination):
	# A live SQLite database can have committed changes in its WAL file.
	import sqlite3
	uri = Path(source).resolve().as_uri() + '?mode=ro'
	with closing(sqlite3.connect(uri, uri=True)) as db, closing(sqlite3.connect(destination)) as copy:
		deadline = time.monotonic() + 15
		def check_lock(status, remaining, total):
			# SQLITE_BUSY and SQLITE_LOCKED are retried indefinitely by backup().
			if status in (5, 6) and time.monotonic() >= deadline:
				raise TimeoutError(os.path.basename(source))
		db.backup(copy, progress=check_lock)
	return destination

def _copy_build_sources(build_path, profile_path, for_build):
	tools_profile = os.path.normcase(os.path.normpath(profile_path))
	addons_source = translatePath('special://home/addons')
	normalized_addons_source = os.path.normcase(os.path.normpath(addons_source))

	profile = translatePath('special://profile')
	profile_root = os.path.normcase(os.path.normpath(profile))
	database_root = os.path.normcase(os.path.join(profile_root, 'Database'))

	def copy_profile_file(source, destination):
		if os.path.normcase(os.path.dirname(source)) == database_root and source.endswith('.db'):
			return _copy_database(source, destination)
		return shutil.copy2(source, destination)

	def temp_directories(source, names):
		if not for_build:
			return set()
		return {name for name in names if name.casefold() in _TEMP_DIRS
				and os.path.isdir(os.path.join(source, name))}

	def ignore_addons(source, names):
		excluded = temp_directories(source, names)
		if os.path.normcase(os.path.normpath(source)) != normalized_addons_source:
			return excluded
		excluded.add('packages')
		if for_build:
			for name in names:
				path = os.path.join(source, name)
				if name not in excluded and os.path.isdir(path):
					if _is_excluded_build_addon(name) or _platform_specific_addon(path):
						excluded.add(name)
		return excluded

	def ignore_build(source, names):
		folder = os.path.normcase(os.path.normpath(source))
		excluded = temp_directories(source, names)
		if folder == os.path.normcase(os.path.dirname(build_path)):
			excluded.add(os.path.basename(build_path))
		if folder == profile_root:
			excluded.update(('backup.zip', 'Thumbnails'))
		if folder == database_root:
			if for_build:
				return {name for name in names if not _is_addons_db(name)}
			return {name for name in names if name.endswith(('.db-wal', '.db-shm', '.db-journal'))
					or (name.startswith('Textures') and name.endswith('.db'))}
		if folder == tools_profile:
			excluded.update(('build', 'build.zip', 'build.zip.tmp', 'backup.zip', 'backup.zip.tmp',
							 'thumbnail_cleanup.marker'))
		return excluded.intersection(names)

	shutil.copytree(
		addons_source,
		os.path.join(build_path, 'addons'),
		ignore=ignore_addons,
	)
	shutil.copytree(
		profile,
		os.path.join(build_path, 'userdata'),
		ignore=ignore_build,
		copy_function=copy_profile_file,
	)

def _zip_build(build_path, archive_path):
	def fail_on_error(error):
		raise error

	with tempfile.TemporaryDirectory(dir=os.path.dirname(archive_path)) as staging:
		temporary_archive = os.path.join(staging, os.path.basename(archive_path))
		with zipfile.ZipFile(temporary_archive, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
			for top_level in ('addons', 'userdata'):
				archive.writestr(top_level + '/', '')
				folder = os.path.join(build_path, top_level)
				for root, dirs, files in os.walk(folder, onerror=fail_on_error):
					for name in files:
						path = os.path.join(root, name)
						archive.write(path, os.path.relpath(path, build_path))
		os.replace(temporary_archive, archive_path)

def _make_archive(title, archive_name, for_build=False):
	choice = 1
	if for_build:
		choice = Dialog().select(title, ['Official', 'Private', L(30105)])
		if choice not in (0, 1):
			return

	profile_path = translatePath(xbmcaddon.Addon().getAddonInfo('profile'))
	build_path = None
	archive_path = _archive_destination(archive_name)
	progress = DialogProgress()
	progress.create(title, L(30171))
	try:
		build_path = tempfile.mkdtemp(prefix='plugin.video.tools.build-', dir=translatePath('special://temp'))
		progress.update(10, L(30177))
		_copy_build_sources(build_path, profile_path, for_build)
		progress.update(65, L(30178))
		_clean_python_cache(build_path)
		userdata_path = os.path.join(build_path, 'userdata')
		if choice == 0:
			_clean_official_addon_data(userdata_path)
			_remove_path(os.path.join(userdata_path, 'favourites.xml'))
		progress.update(80, L(30198) % archive_name)
		os.makedirs(os.path.dirname(archive_path), exist_ok=True)
		_zip_build(build_path, archive_path)
	except Exception as error:
		xbmc.log(L(30201) % error, xbmc.LOGERROR)
		Dialog().ok(title, L(30201) % error)
		return
	finally:
		try:
			if build_path:
				_remove_path(build_path)
		finally:
			progress.close()

	Dialog().ok(L(30180) % title, L(30181) % archive_path)

@plugin.route('/make-backup')
def make_backup():
	_make_archive(L(30172), 'backup.zip')

@plugin.route('/make-build')
def make_build():
	_make_archive(L(30173), 'build.zip', for_build=True)

@plugin.route('/restore-backup')
def restore_backup():
	profile_path = translatePath('special://profile')
	backup_path = _archive_destination('backup.zip')
	legacy_path = os.path.join(profile_path, 'backup.zip')
	if not os.path.isfile(backup_path) and os.path.isfile(legacy_path):
		backup_path = legacy_path
	if not os.path.isfile(backup_path):
		Dialog().ok(L(30174), L(30199) % backup_path)
		return
	if not Dialog().yesno(L(30174), L(30182) % backup_path):
		return

	restore_path = None
	progress = DialogProgress()
	progress.create(L(30174), L(30175))
	try:
		restore_path = tempfile.mkdtemp(prefix='plugin.video.tools.restore-', dir=translatePath('special://temp'))
		_extract_backup(backup_path, restore_path)
		backup_userdata = os.path.join(restore_path, 'userdata')
		backup_addons = os.path.join(restore_path, 'addons')
		if progress.iscanceled():
			return
		progress.update(40, L(30184))
		shutil.copytree(
			backup_addons,
			translatePath('special://home/addons'),
			dirs_exist_ok=True,
		)
		progress.update(75, L(30183))
		profile_root = os.path.normcase(os.path.abspath(profile_path)) + os.sep
		protected = os.path.normcase(os.path.abspath(backup_path)).startswith(profile_root)
		_replace_userdata(backup_userdata, profile_path, backup_path if protected else None)
		xbmc.executebuiltin('UpdateLocalAddons')
		progress.update(100, L(30185))
	except Exception as error:
		xbmc.log(L(30209) % error, xbmc.LOGERROR)
		Dialog().ok(L(30174), L(30202) % error)
		return
	finally:
		try:
			if restore_path:
				_remove_path(restore_path)
		finally:
			progress.close()

	_shutdown_kodi()

@plugin.route('/')
def index():
	_clean_previous_userdata(translatePath('special://profile'))
	add(plugin.handle, plugin.url_for(bundle),ListItem(L(30186)))
	add(plugin.handle, plugin.url_for(make_build), ListItem(L(30173)))
	add(plugin.handle, plugin.url_for(make_backup), ListItem(L(30172)))
	add(plugin.handle, plugin.url_for(restore_backup), ListItem(L(30174)))
	add(plugin.handle, plugin.url_for(set_settings),ListItem(L(30187)))
	add(plugin.handle, plugin.url_for(ftp),ListItem("FTP SERVER"))
	add(plugin.handle, plugin.url_for(speedtest), ListItem("Speedtest"))
	add(plugin.handle, plugin.url_for(showIp), ListItem(L(30188)))
	add(plugin.handle, plugin.url_for(repotest),ListItem(L(30189)))
	add(plugin.handle, plugin.url_for(beenden),ListItem(L(30190)))
	add(plugin.handle, plugin.url_for(buffer), ListItem(L(30191)))
	add(plugin.handle, plugin.url_for(cleanthumbs), ListItem(L(30192)))
	add(plugin.handle, plugin.url_for(ReloadSkin), ListItem("ReloadSkin"))
	add(plugin.handle, plugin.url_for(setmenu), ListItem(L(30193)), True)
	end(plugin.handle)

@plugin.route('/setmenu')
def setmenu():
	addonids = set()
	for base_path in (translatePath('special://home/addons'),
					  translatePath('special://xbmc/addons')):
		try:
			entries = os.listdir(base_path)
		except OSError as error:
			xbmc.log(L(30208) % (base_path, error), xbmc.LOGDEBUG)
			continue
		for addonid in entries:
			settings_file = os.path.join(base_path, addonid, 'resources', 'settings.xml')
			if os.path.isfile(settings_file):
				addonids.add(addonid)
	addons = []
	for addonid in addonids:
		try:
			addon_name = xbmcaddon.Addon(addonid).getAddonInfo('name') or addonid
		except Exception as error:
			xbmc.log(L(30208) % (addonid, error), xbmc.LOGDEBUG)
			addon_name = addonid
		addons.append((addon_name, addonid))
	for addon_name, addonid in sorted(addons, key=lambda item: item[0].casefold()):
		label = L(30194) % addon_name
		add(plugin.handle, plugin.url_for(settings, id=addonid), ListItem(label))
	end(plugin.handle)
	
@plugin.route('/settings/<id>')
def settings(id):
	xbmcaddon.Addon(id).openSettings()

@plugin.route('/speedtest')
def speedtest():
	from resources.lib import speedtest_kodi as speedtest_module
	speedtest_module.main()
	
@plugin.route('/repotest')
def repotest():
	from resources.lib import repotest as repo_test
	repo_test.main()

@plugin.route('/ReloadSkin')
def ReloadSkin():
	xbmc.executebuiltin('ReloadSkin')
	
@plugin.route('/buffer')
def buffer():
	from resources.lib import buffer_settings
	buffer_settings.main()
		
@plugin.route('/ftp')
def ftp():
	from resources.lib import scripts
	if plugin.handle < 0:
		scripts.show()
		return
	# Als Ordner geöffnet (z. B. Skin-Menü oder Favorit): Kodi lädt den Ordner
	# neu, sobald das FTP-Fenster schließt. Deshalb das Tools-Menü auflisten und
	# das Fenster getrennt starten, aber nicht direkt nach dem Schließen.
	index()
	if not scripts.ftp_recently_closed():
		xbmc.executebuiltin('RunPlugin(%s)' % plugin.url_for(ftp))
    
@plugin.route('/beenden')
def beenden():
	from resources.lib import thumbnail_cleanup
	thumbnail_cleanup.cleanup_before_exit()
	_shutdown_kodi()
	
@plugin.route('/showIp')
def showIp():
	addresses = [L(30195) % xbmc.getIPAddress()]
	for label, url in (('IPv6', 'https://v6.ident.me/'),
					   ('IPv4', 'https://v4.ident.me/')):
		try:
			with requests.get(url, timeout=10) as response:
				response.raise_for_status()
				address = response.text.strip() or L(30200)
		except requests.RequestException:
			address = L(30200)
		addresses.append('%s: %s' % (label, address))
	Dialog().ok(L(30204), '\n'.join(addresses))

@plugin.route('/cleanthumbs')
def cleanthumbs():
	if not Dialog().yesno('TOOLS', L(30196)):
		return
	from resources.lib import thumbnail_cleanup
	try:
		for folder in (thumbnail_cleanup.THUMBNAIL_PATH, thumbnail_cleanup.PACKAGES_PATH):
			path = os.path.normpath(translatePath(folder))
			if os.path.isdir(path) and not os.path.islink(path):
				for name in os.listdir(path):
					_remove_path(os.path.join(path, name))
		_remove_path(translatePath(thumbnail_cleanup.MARKER_PATH))
	except OSError as error:
		Dialog().ok('TOOLS', L(30252) % error)
		return
	Dialog().ok('TOOLS', L(30203))
			
@plugin.route('/bundle')
def bundle():
	from resources.lib import scripts
	yesnowindow = Dialog().yesno('TOOLS', L(30176))
	if yesnowindow and scripts.get_packages():
		_shutdown_kodi()
		
@plugin.route('/set_settings')
def set_settings():
	failed = []
	for key, value in guisettings.items():
		request = {'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.SetSettingValue',
				   'params': {'setting': key, 'value': value}}
		try:
			result = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
			if result.get('result') is not True:
				failed.append(key)
		except (RuntimeError, ValueError):
			failed.append(key)
	messages = []
	if failed:
		messages.append(L(30250) % ', '.join(failed))
	try:
		if not _set_pvr_settings():
			messages.append(L(30251))
	except (RuntimeError, OSError, ET.ParseError, ValueError, LookupError) as error:
		messages.append(L(30249) % error)
	Dialog().ok('TOOLS', '\n'.join(messages) or L(30197))
