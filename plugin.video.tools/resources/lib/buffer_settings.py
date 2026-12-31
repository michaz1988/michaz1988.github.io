# -*- coding: utf-8 -*-
"""Video cache settings for Kodi 19/20 and Kodi 21+."""

import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET

import xbmc
from xbmcgui import Dialog
from xbmcvfs import translatePath

from resources.lib.strings import L


MIB = 1024 * 1024


def _suggested_mb():
	label = xbmc.getInfoLabel('System.FreeMemory')
	match = re.fullmatch(r'\s*(\d+(?:[.,]\d+)?)\s*([KMG]?)I?B?\s*', label.upper())
	if not match:
		return None
	value = float(match[1].replace(',', '.'))
	factor = {'K': 1 / 1024, 'G': 1024}.get(match[2], 1)
	return int(value * factor * 0.3) or None


def _rpc(method, **params):
	request = {'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.' + method, 'params': params}
	response = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
	if 'result' not in response:
		raise ValueError(method)
	return response['result']


def _modern_cache(dialog, suggested):
	result = _rpc('GetSettings', level='expert',
				  filter={'section': 'services', 'category': 'filecache'})
	settings = {item['id']: item for item in result['settings']}
	options = settings['filecache.memorysize']['options']
	sizes = sorted({option['value'] for option in options})
	if not sizes:
		raise ValueError('filecache.memorysize')
	recommended = max((size for size in sizes if 0 < size <= (suggested or 0)), default=None)
	selected = None
	if recommended:
		choice = dialog.yesnocustom('Tools', L(30100) % (recommended * MIB, recommended),
									 L(30104), nolabel=L(30105), yeslabel=L(30103))
		if choice == 1:
			selected = recommended
		elif choice != 2:
			return
	if selected is None:
		index = dialog.select(L(30191), [item['label'] for item in options])
		if index < 0:
			return
		selected = options[index]['value']

	values = {'filecache.buffermode': 1, 'filecache.memorysize': selected,
			  'filecache.readfactor': 400}
	previous = {key: settings[key]['value'] for key in values}
	changed = []
	try:
		for key, value in values.items():
			if previous[key] != value:
				if _rpc('SetSettingValue', setting=key, value=value) is not True:
					raise ValueError(key)
				changed.append(key)
	except (ValueError, RuntimeError):
		for key in reversed(changed):
			_rpc('SetSettingValue', setting=key, value=previous[key])
		raise
	dialog.ok('Tools', L(30244) % selected)


def _write_cache(path, size):
	if os.path.exists(path):
		parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
		root = ET.parse(path, parser=parser).getroot()
		if root.tag != 'advancedsettings':
			raise ValueError(root.tag)
	else:
		root = ET.Element('advancedsettings')
	cache = root.find('cache')
	if cache is None:
		cache = ET.SubElement(root, 'cache')
	for key, value in (('memorysize', str(size)), ('buffermode', '1'), ('readfactor', '4.0')):
		item = cache.find(key)
		if item is None:
			item = ET.SubElement(cache, key)
		item.text = value
	with tempfile.TemporaryDirectory(dir=os.path.dirname(path)) as staging:
		temporary = os.path.join(staging, 'advancedsettings.xml')
		ET.ElementTree(root).write(temporary, encoding='utf-8', xml_declaration=True)
		os.replace(temporary, path)


def _legacy_cache(dialog, suggested):
	choice = 2
	if suggested:
		choice = dialog.yesnocustom('Tools', L(30100) % (suggested * MIB, suggested),
									 L(30104), nolabel=L(30105), yeslabel=L(30103))
	if choice == 1:
		size = suggested * MIB
	elif choice == 2:
		keyboard = xbmc.Keyboard(str(suggested * MIB) if suggested else '', L(30241))
		keyboard.doModal()
		if not keyboard.isConfirmed():
			return
		value = keyboard.getText().strip()
		if not re.fullmatch(r'[0-9]{1,10}', value) or int(value) > 4294967295:
			dialog.ok('Tools', L(30245))
			return
		size = int(value)
	else:
		return
	_write_cache(translatePath('special://home/userdata/advancedsettings.xml'), size)
	dialog.ok('Tools', L(30101) % suggested if choice == 1 else L(30102))
	xbmc.executebuiltin('Quit')


def main():
	dialog = Dialog()
	try:
		version = int(xbmc.getInfoLabel('System.BuildVersion').split('.')[0])
		if version >= 21:
			_modern_cache(dialog, _suggested_mb())
		else:
			_legacy_cache(dialog, _suggested_mb())
	except (ET.ParseError, OSError, LookupError, TypeError, ValueError, RuntimeError) as error:
		xbmc.log(L(30246) % error, xbmc.LOGERROR)
		dialog.ok('Tools', L(30246) % error)
