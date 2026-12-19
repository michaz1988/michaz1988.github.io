# -*- coding: utf-8 -*-
# Copyright 2012 Matt Martz
# All Rights Reserved.
#
#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.
#
# Geändert: auf Basis von speedtest-cli 2.1.4b1 (https://github.com/sivel/speedtest-cli)
# für plugin.video.tools auf Python 3 und die reine Messung gekürzt.
"""Messkern für speedtest.net: Konfiguration, Serverwahl, Download, Upload."""

import gzip
import http.client
import json
import math
import platform
import threading
import time
import xml.etree.ElementTree as ET
from urllib.parse import urlparse
from urllib.request import Request, urlopen

CONFIG_URL = 'https://www.speedtest.net/speedtest-config.php'
SERVER_URLS = (
	'https://www.speedtest.net/api/js/config-sdk',
	'https://www.speedtest.net/api/js/servers?engine=js&https_functional=true&limit=20',
)
USER_AGENT = 'Mozilla/5.0 (%s; U; %s; en-us) Python/%s (KHTML, like Gecko) speedtest-cli/2.1.4b1' % (
	platform.system(), platform.architecture()[0], platform.python_version())
DOWNLOAD_SIZES = (350, 500, 750, 1000, 1500, 2000, 2500, 3000, 3500, 4000)
UPLOAD_SIZES = (32768, 65536, 131072, 262144, 524288, 1048576, 7340032)
NETWORK_ERRORS = (OSError, http.client.HTTPException)


class SpeedtestError(Exception):
	"""Messung nicht möglich."""


class Cancelled(Exception):
	"""Messung wurde über das Stopp-Event beendet."""


class _Stopped(Exception):
	"""Bricht einen laufenden Upload ab (Zeit um oder Abbruch)."""


def _distance(origin, destination):
	"""Entfernung zweier (Breite, Länge) in km."""
	lat1, lon1 = origin
	lat2, lon2 = destination
	a = (math.sin(math.radians(lat2 - lat1) / 2) ** 2
		 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
		 * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
	return 6371 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _is_true(value):
	return str(value).lower() in ('1', 'true')


class _UploadBody:
	"""Dateiähnliche Uploaddaten, die sich mitten in der Übertragung stoppen lassen."""

	BLOCK = b'0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ' * 512

	def __init__(self, size, transfer):
		self.remaining = size
		self.transfer = transfer
		self.prefix = b'content1='

	def read(self, amount=8192):
		if self.transfer.stopped():
			raise _Stopped()
		chunk = (self.prefix + self.BLOCK)[:min(amount, self.remaining)]
		self.prefix = b''
		self.remaining -= len(chunk)
		self.transfer.add(len(chunk))
		return chunk


class _Transfer:
	"""Arbeitet Aufträge parallel ab, bis alle fertig sind oder die Zeit um ist."""

	def __init__(self, jobs, worker, threads, duration, shutdown_event):
		self.total_jobs = len(jobs)
		self.done_jobs = 0
		self.bytes = 0
		self.error = None
		self._jobs = iter(jobs)
		self._worker = worker
		self._duration = duration
		self._shutdown_event = shutdown_event
		self._finished = threading.Event()
		self._lock = threading.Lock()
		self._threads = [threading.Thread(target=self._run) for _ in range(threads)]

	def add(self, amount):
		with self._lock:
			self.bytes += amount

	def stopped(self):
		return (self._shutdown_event.is_set() or self._finished.is_set()
				or time.monotonic() - self._start >= self._duration)

	def _run(self):
		while not self.stopped():
			with self._lock:
				job = next(self._jobs, None)
			if job is None:
				return
			try:
				self._worker(job, self)
			except _Stopped:
				return
			except NETWORK_ERRORS as error:
				self.error = error
			with self._lock:
				self.done_jobs += 1

	def run(self, callback):
		"""Liefert bit/s; callback(Anteil 0..1, bit/s) wird laufend aufgerufen."""
		self._start = time.monotonic()
		try:
			for thread in self._threads:
				thread.start()
			while True:
				running = any(thread.is_alive() for thread in self._threads)
				elapsed = max(time.monotonic() - self._start, 0.001)
				speed = self.bytes * 8.0 / elapsed
				if self._shutdown_event.is_set():
					raise Cancelled()
				callback(min(max(elapsed / self._duration,
								 self.done_jobs / self.total_jobs), 1.0), speed)
				if not running or elapsed >= self._duration:
					break
				self._shutdown_event.wait(0.1)
		finally:
			self._finished.set()
		# Restliche Verbindungen kurz auslaufen lassen, damit sie die nächste
		# Messung nicht verfälschen.
		limit = time.monotonic() + 2
		for thread in self._threads:
			thread.join(max(limit - time.monotonic(), 0))
		if not self.bytes:
			raise SpeedtestError(self.error or 'no data transferred')
		return speed


class Speedtest:

	def __init__(self, timeout=10, shutdown_event=None):
		self._timeout = timeout
		self._shutdown_event = shutdown_event or threading.Event()
		self.client = {}
		self.servers = []
		self.best = {}
		self._load_config()

	def _check_cancelled(self):
		if self._shutdown_event.is_set():
			raise Cancelled()

	def _open(self, url, data=None, headers=None):
		self._check_cancelled()
		request = Request(url, data=data, headers={
			'User-Agent': USER_AGENT, 'Cache-Control': 'no-cache', **(headers or {})})
		return urlopen(request, timeout=self._timeout)

	def _fetch(self, url, **headers):
		headers['Accept-Encoding'] = 'gzip'
		with self._open(url, headers=headers) as response:
			content = response.read()
			if response.headers.get('Content-Encoding') == 'gzip':
				content = gzip.decompress(content)
		return content

	@staticmethod
	def _bust(url, number):
		"""Hängt einen eindeutigen Parameter gegen Zwischenspeicher an."""
		return '%s?x=%d.%d' % (url, time.time() * 1000, number)

	def _load_config(self):
		try:
			root = ET.fromstring(self._fetch(CONFIG_URL))
			self.client = dict(root.find('client').attrib)
			server = root.find('server-config').attrib
			download = root.find('download').attrib
			upload = root.find('upload').attrib
			self._position = (float(self.client['lat']), float(self.client['lon']))
			self._ignored = {int(i) for i in server['ignoreids'].split(',') if i}
			self._download_threads = int(server['threadcount']) * 2
			self._download_count = int(download['threadsperurl'])
			self._download_time = int(download['testlength'])
			self._upload_threads = int(upload['threads'])
			self._upload_time = int(upload['testlength'])
			self._upload_sizes = UPLOAD_SIZES[int(upload['ratio']) - 1:]
			self._upload_count = math.ceil(
				int(upload['maxchunkcount']) / len(self._upload_sizes))
		except (ET.ParseError, AttributeError, KeyError, ValueError,
				ZeroDivisionError) as error:
			raise SpeedtestError('invalid configuration: %r' % error)

	def get_servers(self):
		"""Lädt die Server in der Nähe, nach Entfernung sortiert."""
		failure = None
		for url in SERVER_URLS:
			try:
				data = json.loads(self._fetch(
					url, Accept='application/json', Referer='https://www.speedtest.net/'))
			except NETWORK_ERRORS + (ValueError, EOFError) as error:
				failure = error
				continue
			entries = data.get('servers') if isinstance(data, dict) else data
			servers = []
			for entry in entries or []:
				try:
					if (int(entry['id']) in self._ignored
							or not _is_true(entry.get('https_functional'))):
						continue
					servers.append(dict(
						entry,
						base='https://%s/speedtest' % entry['host'],
						d=_distance(self._position,
									(float(entry['lat']), float(entry['lon']))),
					))
				except (AttributeError, KeyError, TypeError, ValueError):
					continue
			if servers:
				self.servers = sorted(servers, key=lambda server: server['d'])
				return self.servers
		raise SpeedtestError('no servers found: %s' % failure)

	def _latency(self, server):
		"""Mittlere Antwortzeit in ms oder None. Die erste Anfrage zählt nicht,
		weil sie den Verbindungsaufbau enthält."""
		url = urlparse(server['base'])
		connection = http.client.HTTPSConnection(url.netloc, timeout=self._timeout)
		times = []
		try:
			for number in range(4):
				self._check_cancelled()
				start = time.perf_counter()
				connection.request(
					'GET', self._bust(url.path + '/latency.txt', number),
					headers={'User-Agent': USER_AGENT})
				response = connection.getresponse()
				elapsed = time.perf_counter() - start
				if not response.read().startswith(b'test=test') or response.status != 200:
					break
				if number:
					times.append(elapsed)
		except NETWORK_ERRORS:
			pass
		finally:
			connection.close()
		return round(sum(times) / len(times) * 1000, 3) if times else None

	def get_best_server(self, limit=5):
		"""Wählt unter den nächsten Servern den mit der kürzesten Antwortzeit."""
		servers = self.servers or self.get_servers()
		preferred = [server for server in servers
					 if _is_true(server.get('force_ping_select'))]
		reachable = []
		for server in (preferred or servers)[:limit]:
			latency = self._latency(server)
			if latency is not None:
				reachable.append(dict(server, latency=latency))
		if not reachable:
			raise SpeedtestError('no server reachable')
		self.best = min(reachable, key=lambda server: server['latency'])
		return self.best

	def download(self, callback):
		def worker(url, transfer):
			with self._open(url) as response:
				while not transfer.stopped():
					# read1 liefert sofort, was da ist, und blockiert nicht bis 64 KB
					chunk = response.read1(65536)
					if not chunk:
						break
					transfer.add(len(chunk))

		sizes = [size for size in DOWNLOAD_SIZES for _ in range(self._download_count)]
		jobs = [self._bust('%s/random%dx%d.jpg' % (self.best['base'], size, size), number)
				for number, size in enumerate(sizes)]
		speed = _Transfer(jobs, worker, self._download_threads,
						  self._download_time, self._shutdown_event).run(callback)
		if speed > 100000:
			self._upload_threads = 8
		return speed

	def upload(self, callback):
		def worker(job, transfer):
			number, size = job
			with self._open(
					self._bust(self.best['base'] + '/upload.php', number),
					data=_UploadBody(size, transfer),
					headers={'Content-length': str(size),
							 'Content-type': 'application/x-www-form-urlencoded'}) as response:
				response.read(11)

		jobs = list(enumerate(
			size for size in self._upload_sizes for _ in range(self._upload_count)))
		return _Transfer(jobs, worker, self._upload_threads,
						 self._upload_time, self._shutdown_event).run(callback)
