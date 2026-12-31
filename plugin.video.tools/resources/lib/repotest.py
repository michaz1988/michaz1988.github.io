# -*- coding: utf-8 -*-
"""Check the index URLs advertised by installed Kodi repositories."""

import os
import xml.etree.ElementTree as ET

import requests
import xbmc
import xbmcgui
from xbmcvfs import translatePath

from resources.lib.strings import L


def _indexes(directory):
	try:
		root = ET.parse(os.path.join(directory, 'addon.xml')).getroot()
	except (OSError, ET.ParseError, LookupError, ValueError):
		return os.path.basename(directory), []
	name = root.get('name') or os.path.basename(directory)
	urls = []
	for extension in root.findall("./extension[@point='xbmc.addon.repository']"):
		for info in extension.iter('info'):
			url = (info.text or '').strip()
			if url and url not in urls:
				urls.append(url)
	return name, urls


def _status(url, messages):
	try:
		with requests.get(url, stream=True, timeout=10) as response:
			code = str(response.status_code)
	except requests.RequestException:
		return L(30200)
	return messages.get(code, 'HTTP ' + code)


def main():
	home = translatePath('special://home/addons')
	monitor = xbmc.Monitor()
	progress = xbmcgui.DialogProgress()
	progress.create('TOOLS', L(30233))
	output = []
	try:
		messages = {label.split(' ', 1)[0]: label for label in map(L, range(30106, 30169))}
		repositories = sorted(
			entry.path for entry in os.scandir(home)
			if 'repository' in entry.name.lower() and entry.is_dir()
		)
		for index, directory in enumerate(repositories):
			name, urls = _indexes(directory)
			if not urls:
				output.append('%s = %s' % (name, L(30242)))
			for number, url in enumerate(urls, 1):
				if progress.iscanceled() or monitor.abortRequested():
					return
				label = name if len(urls) == 1 else '%s (%d/%d)' % (name, number, len(urls))
				progress.update(index * 100 // len(repositories), L(30234) + label)
				output.append('%s = %s' % (label, _status(url, messages)))
			progress.update((index + 1) * 100 // len(repositories))
		if progress.iscanceled() or monitor.abortRequested():
			return
	except OSError as error:
		output.append(str(error))
	finally:
		progress.close()
	if not monitor.abortRequested():
		xbmcgui.Dialog().textviewer('REPO TESTER', '\n'.join(output) or L(30243))
