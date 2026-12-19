# -*- coding: utf-8 -*-
"""Kodi-Oberfläche für den Speedtest."""

import threading
from resources.lib.strings import L

import xbmc
import xbmcgui

from resources.lib.speedtest import Cancelled, Speedtest


TITLE = 'Speedtest'


class _Worker(threading.Thread):
	"""Misst im Hintergrund, damit der Dialog jederzeit auf Abbrechen reagiert."""

	def __init__(self):
		super().__init__()
		self.shutdown_event = threading.Event()
		self.status = (0, L(30220))
		self.result = None
		self.error = None

	def run(self):
		try:
			self.result = self._measure()
		except Cancelled:
			pass
		except Exception as error:
			self.error = error

	def _transfer_callback(self, start_percent, span, label):
		def callback(fraction, speed):
			self.status = (start_percent + int(span * fraction),
						   L(30229) % (label, speed / 1000000.0))
		return callback

	def _measure(self):
		self.status = (2, L(30221))
		test = Speedtest(timeout=10, shutdown_event=self.shutdown_event)

		self.status = (8, L(30223) % test.client.get('isp', L(30222)))
		test.get_servers()

		self.status = (15, L(30224))
		server = test.get_best_server()
		name = server.get('name', L(30225))
		sponsor = server.get('sponsor', L(30225))

		download = test.download(self._transfer_callback(
			20, 43, L(30226) % (sponsor, name)))
		upload = test.upload(self._transfer_callback(
			65, 33, L(30227) % (sponsor, name)))

		self.status = (100, L(30228))
		return {
			'download': download / 1000000.0,
			'upload': upload / 1000000.0,
			'ping': server['latency'],
			'server': name,
			'sponsor': sponsor,
		}


def run_test():
	"""Liefert das Ergebnis oder None, wenn abgebrochen wurde."""
	monitor = xbmc.Monitor()
	progress = xbmcgui.DialogProgress()
	worker = _Worker()
	progress.create(TITLE, worker.status[1])
	try:
		worker.start()
		while worker.is_alive():
			if progress.iscanceled() or monitor.waitForAbort(0.1):
				return None
			progress.update(*worker.status)
	finally:
		worker.shutdown_event.set()
		progress.close()
	if worker.error:
		raise worker.error
	return worker.result


def main():
	try:
		result = run_test()
	except Exception as error:
		xbmc.log(L(30232) % error, xbmc.LOGERROR)
		xbmcgui.Dialog().ok(
			TITLE,
			L(30230) % error,
		)
		return
	if result is None:
		xbmc.log(L(30231), xbmc.LOGINFO)
		return

	xbmcgui.Dialog().ok(
		TITLE,
		'Download: %.2f Mbit/s\n'
		'Upload: %.2f Mbit/s\n'
		'Ping: %.2f ms\n'
		'Server: %s (%s)' % (
			result['download'],
			result['upload'],
			result['ping'],
			result['sponsor'],
			result['server'],
		),
	)

