# -*- coding: utf-8 -*-
import json
import os
import shutil
import tempfile
import threading
import time
import zipfile
import zlib
from resources.lib.strings import L

import requests
import xbmc, xbmcaddon, xbmcgui
from resources.lib.pyftpdlib.authorizers import DummyAuthorizer
from resources.lib.pyftpdlib.handlers import FTPHandler
from resources.lib.pyftpdlib.servers import FTPServer
from xbmcvfs import translatePath

addon = xbmcaddon.Addon()
addonInfo = addon.getAddonInfo
addonPath = addonInfo('path')
ftppath = translatePath('special://home')
dialog = xbmcgui.Dialog()
monitor = xbmc.Monitor()
WINDOW_HOME = xbmcgui.Window(10000)
FTP_SERVER_PORT_PROPERTY = 'plugin.video.tools.ftp.port'
FTP_CLOSED_PROPERTY = 'plugin.video.tools.ftp.closed'

def localize(id):
	return xbmc.getLocalizedString(id)

def get(key):
	return WINDOW_HOME.getProperty(key)

def xbmcNotify(heading, message, icon=xbmcgui.NOTIFICATION_ERROR):
	dialog.notification(heading=heading, message=message, icon=icon)

def convert_size(num, suffix='B'):
	for unit in ['', 'K', 'M', 'G', 'T']:
		if abs(num) < 1024.0:
			return "%3.02f %s%s" % (num, unit, suffix)
		num /= 1024.0
	return "%.02f %s%s" % (num, 'P', suffix)

class FtpThread(threading.Thread):

    def __init__(self, server, port):
        super(FtpThread, self).__init__()
        self.daemon = False
        self.server = server
        self.port = str(port)

    def run(self):
        try:
            while (not monitor.abortRequested() and
                   get(FTP_SERVER_PORT_PROPERTY) == self.port):
                # serve_forever() würde bei jedem Durchlauf den Start loggen
                self.server.ioloop.loop(0.5, False)
        except Exception as e:
            xbmc.log('Failed running FTP server: %r' % e, xbmc.LOGERROR)
        finally:
            self.server.close_all()
            if get(FTP_SERVER_PORT_PROPERTY) == self.port:
                WINDOW_HOME.clearProperty(FTP_SERVER_PORT_PROPERTY)


class MyAuthorizer(DummyAuthorizer):

    def validate_authentication(self, username, password, handler):
        handler.username = 'anonymous'
        DummyAuthorizer.validate_authentication(self, handler.username, password, handler)


class FtpWindow(xbmcgui.WindowXML):
    CANCEL_BUTTON_ID = 301
    BACKGROUND_BUTTON_ID = 302
    server = None
    run_in_background = False

    @classmethod
    def create(cls):
        return cls('ftp.xml', addonPath, 'Main', '1080i')

    def onInit(self):
        try:
            self.setProperty('LocalIP0' , xbmc.getIPAddress())
            self.run_in_background = False

            running_port = get(FTP_SERVER_PORT_PROPERTY)
            if running_port:
                self.setProperty('Port', running_port)
                self.setProperty('Started', 'true')
                return

            authorizer = MyAuthorizer()
            authorizer.add_anonymous(ftppath, perm='elradfmw')
            handler = FTPHandler
            handler.authorizer = authorizer
            ports = [3721, 3722, 3723]
            for port in ports:
                try:
                    self.server = FTPServer(('0.0.0.0', port), handler)
                except Exception as e:
                    xbmc.log('Failed starting FTP on port %s: %r' % (port, e), xbmc.LOGERROR)
                    self.server = None
                else:
                    break

            if self.server is None:
                xbmcNotify(localize(257), localize(39525))
                self.close()
                return
            self.setProperty('Port', str(port))
            self.setProperty('Started', 'true')
            WINDOW_HOME.setProperty(FTP_SERVER_PORT_PROPERTY, str(port))
            FtpThread(self.server, port).start()
        except Exception as e:
            xbmc.log('Failed starting FTP server: %r' % e, xbmc.LOGERROR)
            import traceback
            traceback.print_exc()
            xbmcNotify(localize(257), localize(39526))
            self.close()

        return

    def onClick(self, controlID):
        if controlID == self.CANCEL_BUTTON_ID:
            WINDOW_HOME.clearProperty(FTP_SERVER_PORT_PROPERTY)
            self.close()
        elif controlID == self.BACKGROUND_BUTTON_ID:
            self.run_in_background = True
            xbmcNotify('FTP SERVER', L(30211),
                       xbmcgui.NOTIFICATION_INFO)
            self.close()

    def onAction(self, action):
        if action.getId() in (xbmcgui.ACTION_PREVIOUS_MENU, xbmcgui.ACTION_NAV_BACK):
            self.onClick(self.CANCEL_BUTTON_ID)

    def close(self):
        # vor dem Schließen setzen: Kodi lädt den Ordner dahinter sofort neu
        WINDOW_HOME.setProperty(FTP_CLOSED_PROPERTY, str(time.time()))
        super(FtpWindow, self).close()

    def doModal(self):
        try:
            return xbmcgui.WindowXML.doModal(self)
        finally:
            if self.server and not self.run_in_background:
                self.server.close_all()

def ftp_recently_closed(seconds=5):
    try:
        return 0 <= time.time() - float(get(FTP_CLOSED_PROPERTY)) < seconds
    except ValueError:
        return False

def show():
    # Ladeanzeige abwarten, sonst bricht Dialog.Close das Laden des Ordners ab
    for _ in range(50):
        if not xbmc.getCondVisibility(
                'Window.IsActive(busydialog) | Window.IsActive(busydialognocancel)'):
            break
        if monitor.waitForAbort(0.1):
            return
    xbmc.executebuiltin('Dialog.Close(all,true)')
    FtpWindow.create().doModal()

def _download(url, target):
	progress = xbmcgui.DialogProgress()
	progress.create('TOOLS', L(30212))
	try:
		with requests.get(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept-Encoding': 'identity'},
						  stream=True, timeout=(10, 30)) as response:
			response.raise_for_status()
			length = response.headers.get('content-length', '')
			total = int(length) if length.isdigit() and not response.headers.get('content-encoding') else 0
			downloaded = 0
			start = time.monotonic()
			for chunk in response.iter_content(chunk_size=128 * 1024):
				if monitor.abortRequested() or progress.iscanceled():
					return False
				target.write(chunk)
				downloaded += len(chunk)
				speed = downloaded / max(time.monotonic() - start, 0.001)
				line = convert_size(downloaded)
				if total:
					line += ' / ' + convert_size(total)
					eta = int(max(total - downloaded, 0) / max(speed, 1))
					line += '   ETA %02d:%02d' % divmod(eta, 60)
				progress.update(min(100, downloaded * 100 // total) if total else 0,
								line + '\n' + convert_size(speed) + '/s')
			if total and downloaded != total:
				raise ValueError(L(30247))
			return not progress.iscanceled() and not monitor.abortRequested()
	finally:
		progress.close()


class Unpacker:
	def __init__(self):
		self.progress_dialog = xbmcgui.DialogProgress()

	@staticmethod
	def _destination(output_path, member):
		name = member.filename.replace('\\', '/')
		normalized = os.path.normpath(name)
		output_root = os.path.realpath(output_path)
		destination = os.path.abspath(os.path.join(output_root, normalized))
		mode = (member.external_attr >> 16) & 0o170000
		if (
			name.startswith('/')
			or '..' in name.split('/')
			or normalized in ('', '.')
			or os.path.commonpath((output_root, os.path.realpath(destination))) != output_root
			or mode == 0o120000
		):
			raise ValueError(L(30210) % member.filename)
		return destination

	@staticmethod
	def _extract_atomic(archive, member, destination):
		if member.is_dir():
			os.makedirs(destination, exist_ok=True)
			return
		parent = os.path.dirname(destination)
		os.makedirs(parent, exist_ok=True)
		descriptor, temporary_path = tempfile.mkstemp(
			prefix='.plugin.video.tools-',
			dir=parent,
		)
		try:
			with os.fdopen(descriptor, 'wb') as target, archive.open(member, 'r') as source:
				shutil.copyfileobj(source, target, 1024 * 1024)
			os.replace(temporary_path, destination)
		finally:
			if os.path.exists(temporary_path):
				os.remove(temporary_path)

	def unpack(self, _in, _out):
		self.progress_dialog.create("TOOLS", L(30213))
		self.progress_dialog.update(0)
		count = 0
		size = 0
		try:
			with zipfile.ZipFile(_in, 'r') as zin:
				items = zin.infolist()
				if not items:
					raise ValueError(L(30240))
				destinations = [self._destination(_out, item) for item in items]
				if zin.testzip() is not None:
					raise zipfile.BadZipFile(L(30247))
				if self.progress_dialog.iscanceled() or monitor.abortRequested():
					return False
				nFiles = float(len(items))
				zipsize = convert_size(sum(item.file_size for item in items))
				for item, destination in zip(items, destinations):
					count += 1
					prog = int(count / nFiles * 100)
					size += item.file_size
					line1 = '[COLOR {0}][B]File:[/B][/COLOR] [COLOR {1}]{2}/{3}[/COLOR] '.format('white','limegreen',count,int(nFiles))
					line2 = '[COLOR {0}][B]Size:[/B][/COLOR] [COLOR {1}]{2}/{3}[/COLOR]'.format('white','limegreen',convert_size(size),zipsize)
					line3 = '[COLOR {0}]{1}[/COLOR]'.format('limegreen', str(item.filename).split('/')[-1])
					self._extract_atomic(zin, item, destination)
					self.progress_dialog.update(prog, line1+"\n"+line2+"\n"+line3)
			return True
		finally:
			self.progress_dialog.close()

def get_packages():
	home = translatePath('special://home')
	try:
		with tempfile.TemporaryFile(dir=translatePath('special://temp')) as data:
			if not _download(addon.getSetting('build'), data):
				return False
			data.seek(0)
			if not Unpacker().unpack(data, home):
				return False
	except (requests.RequestException, OSError, ValueError, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as error:
		# Request errors can include the configured URL and its credentials.
		detail = type(error).__name__ if isinstance(error, requests.RequestException) else str(error)
		xbmc.log(L(30248) % detail, xbmc.LOGERROR)
		dialog.ok('TOOLS', L(30248) % detail)
		return False

	xbmc.executebuiltin('InstallAddon(pvr.iptvsimple)')
	xbmc.executebuiltin('SendClick(11)')
	xbmc.executebuiltin('UpdateLocalAddons')
	time.sleep(1)
	addons = ['pvr.iptvsimple', 'inputstream.adaptive', 'inputstream.ffmpegdirect', 'inputstream.rtmp']
	for entry in os.scandir(os.path.join(home, 'addons')):
		if entry.is_dir() and os.path.isfile(os.path.join(entry.path, 'addon.xml')):
			addons.append(entry.name)
	for addon_id in dict.fromkeys(addons):
		xbmc.executeJSONRPC(json.dumps({
			'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.SetAddonEnabled',
			'params': {'addonid': addon_id, 'enabled': True},
		}))
	return True
