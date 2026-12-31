"""Offline regression tests. Run python -B -m unittest discover -s .github/tests."""

import ast
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import xml.etree.ElementTree as ET
import zipfile

import requests


ROOT = Path(__file__).resolve().parents[2]


def catalog(locale):
    path = ROOT / 'resources/language' / ('resource.language.' + locale) / 'strings.po'
    strings = {}
    for entry in path.read_text(encoding='utf-8').split('\n\n'):
        if entry.startswith('msgctxt "#'):
            context, source, translation = entry.splitlines()
            key = int(context.split('#')[1].rstrip('"'))
            strings[key] = (ast.literal_eval(source[6:]), ast.literal_eval(translation[7:]))
    return strings


english = catalog('en_gb')
xbmc = MagicMock()
gui = MagicMock()
gui.WindowXML = object
vfs = MagicMock()
addon = MagicMock()
addon.getLocalizedString.side_effect = lambda key: english[key][0]
addon.getAddonInfo.side_effect = lambda key: 'special://profile/addon_data/plugin.video.tools'
routing = MagicMock()
routing.Plugin.return_value.route.side_effect = lambda route: lambda function: function
stubs = {
    'xbmc': xbmc, 'xbmcgui': gui, 'xbmcaddon': MagicMock(Addon=MagicMock(return_value=addon)),
    'xbmcplugin': MagicMock(), 'xbmcvfs': vfs, 'routing': routing,
}
originals = {name: sys.modules.get(name) for name in stubs}
sys.modules.update(stubs)
from resources.lib import buffer_settings, repotest, scripts, tools


def tearDownModule():
    for name, module in originals.items():
        if module is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = module


class ToolsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = self.home = Path(temp.name)
        self.profile = home / 'userdata'
        self.tools_dir = self.profile / 'addon_data/plugin.video.tools'
        self.tools_dir.mkdir(parents=True)
        (home / 'temp').mkdir()
        (home / 'addons').mkdir()
        (self.profile / 'settings.xml').write_text('original')
        self.backup = self.tools_dir / 'backup.zip'
        vfs.translatePath.side_effect = lambda p: (p.replace('special://profile', str(self.profile))
            .replace('special://home', str(home)).replace('special://temp', str(home / 'temp')))
        xbmc.reset_mock()
        gui.reset_mock()
        xbmc.getCondVisibility.return_value = False
        xbmc.Monitor.return_value.abortRequested.return_value = False
        self.dialog = gui.Dialog.return_value
        self.dialog.yesno.return_value = True
        self.progress = gui.DialogProgress.return_value
        self.progress.iscanceled.return_value = False
        shutdown = patch.object(tools, '_shutdown_kodi')
        self.shutdown = shutdown.start()
        self.addCleanup(shutdown.stop)

    def test_backup_round_trip(self):
        database = self.profile / 'Database/MyVideos131.db'
        database.parent.mkdir()
        db = sqlite3.connect(database)
        try:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE movies(name TEXT)')
            db.execute("INSERT INTO movies VALUES('Test')")
            db.commit()
            tools.make_backup()
            tools.make_backup()
        finally:
            db.close()
        with zipfile.ZipFile(self.backup) as z:
            self.assertIn('userdata/Database/MyVideos131.db', z.namelist())
            self.assertFalse(any(name.endswith(('-wal', '-shm')) for name in z.namelist()))
            self.assertFalse(any('backup.zip' in name for name in z.namelist()))
        original_archive = self.backup.read_bytes()
        (self.profile / 'settings.xml').write_text('changed')
        tools.restore_backup()
        self.shutdown.assert_called_once()
        self.assertEqual((self.profile / 'settings.xml').read_text(), 'original')
        self.assertEqual(self.backup.read_bytes(), original_archive)
        db = sqlite3.connect(database)
        try:
            self.assertEqual(db.execute('SELECT name FROM movies').fetchone(), ('Test',))
        finally:
            db.close()

    def test_build_excludes_library(self):
        db = self.profile / 'Database'
        db.mkdir()
        (db / 'MyVideos131.db').touch()
        (db / 'Addons33.db').touch()
        self.dialog.select.return_value = 1
        tools.make_build()
        with zipfile.ZipFile(self.tools_dir / 'build.zip') as archive:
            self.assertNotIn('userdata/Database/MyVideos131.db', archive.namelist())
            self.assertIn('userdata/Database/Addons33.db', archive.namelist())

    def test_platform_filter_for_both_builds_and_backup(self):
        addons = self.home / 'addons'
        portable = {
            'plugin.video.portable': '<requires><import addon="inputstream.adaptive"/></requires>'
                                     '<extension point="xbmc.python.pluginsource" library="main.py"/>',
            'skin.sample': '<extension point="xbmc.addon.metadata"><platform> all </platform></extension>',
            'screensaver.python': '<extension point="xbmc.ui.screensaver" library="main.py"/>',
        }
        excluded = {
            'plugin.video.android': '<extension point="xbmc.addon.metadata">'
                                    '<platform>android-armv7 android-aarch64</platform></extension>',
            'script.linux': '<platform>linux</platform>',
            'script.library': '<extension library_windows="test.dll"/><platform>all</platform>',
            'script.external': '<extension library="libtest.so.2.0"/>',
            'pvr.example': '<extension point="kodi.pvrclient"/>',
            'game.example': '<requires><import addon="kodi.binary.instance.game"/></requires>',
            'script.native': '<platform>all</platform>',
            'plugin.video.tools': '<platform>all</platform>',
            'metadata.sample': '<platform>all</platform>',
        }
        for name, body in {**portable, **excluded}.items():
            folder = addons / name
            folder.mkdir()
            (folder / 'addon.xml').write_text(f'<addon id="{name}">{body}</addon>')
        native = addons / 'script.native/resources/lib/example.PYD'
        native.parent.mkdir(parents=True)
        native.write_bytes(b'example')
        settings = self.profile / 'addon_data/pvr.example/settings.xml'
        settings.parent.mkdir()
        settings.write_text('<settings/>')

        for choice in (0, 1):
            with self.subTest(choice=choice):
                self.dialog.select.return_value = choice
                tools.make_build()
                with zipfile.ZipFile(self.tools_dir / 'build.zip') as archive:
                    contents = {path.split('/')[1] for path in archive.namelist()
                                if path.startswith('addons/') and path != 'addons/'}
                    self.assertEqual(contents, set(portable))
                    self.assertIn('userdata/addon_data/pvr.example/settings.xml', archive.namelist())
                self.assertTrue(native.exists())
        tools.make_backup()
        with zipfile.ZipFile(self.backup) as archive:
            for name in excluded:
                self.assertIn(f'addons/{name}/addon.xml', archive.namelist())
            self.assertIn('addons/script.native/resources/lib/example.PYD', archive.namelist())

    def test_temp_directories_are_excluded_only_from_builds(self):
        omitted = {
            'addons/temp/download.zip',
            'addons/script.example/resources/Temp/old.dll',
            'addons/script.example/.tmp/partial',
            'userdata/TMP/cache',
            'userdata/addon_data/script.example/nested/.Temp/data',
            'userdata/profiles/second/temporary/file',
        }
        kept = {
            'addons/script.example/addon.xml',
            'addons/script.example/templates/layout.xml',
            'userdata/addon_data/script.example/temp',
            'userdata/temperature/reading',
        }
        for name in omitted | kept:
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('<addon/>' if name.endswith('addon.xml') else 'data')
        for choice in (0, 1):
            with self.subTest(choice=choice):
                self.dialog.select.return_value = choice
                tools.make_build()
                with zipfile.ZipFile(self.tools_dir / 'build.zip') as archive:
                    contents = set(archive.namelist())
                    self.assertFalse(omitted & contents)
                    self.assertTrue(kept <= contents)
        tools.make_backup()
        with zipfile.ZipFile(self.backup) as archive:
            self.assertTrue(omitted <= set(archive.namelist()))

    def test_embedded_native_libraries(self):
        folder = self.home / 'addons/script.module.test'
        folder.mkdir()
        (folder / 'addon.xml').write_text('<addon/>')
        for filename in ('module.so', 'helper.so.1.3', 'library.dylib', 'plugin.DLL', 'helper.exe'):
            with self.subTest(filename=filename):
                file = folder / filename
                file.touch()
                self.assertTrue(tools._platform_specific_addon(folder))
                file.unlink()
        (folder / 'lib.so.txt').touch()
        self.assertFalse(tools._platform_specific_addon(folder))

    def test_unreadable_manifest_skipped_in_build(self):
        folder = self.home / 'addons/script.broken'
        folder.mkdir()
        self.assertTrue(tools._platform_specific_addon(folder))
        (folder / 'addon.xml').write_text('<broken')
        self.assertTrue(tools._platform_specific_addon(folder))

    def test_restore_cancel(self):
        tools.make_backup()
        self.dialog.yesno.return_value = False
        (self.profile / 'settings.xml').write_text('keep')
        tools.restore_backup()
        self.assertEqual((self.profile / 'settings.xml').read_text(), 'keep')
        self.shutdown.assert_not_called()

    def test_restore_rejects_bad_archive(self):
        for name in ('userdata/', 'userdata/../other', 'userdata', 'addons/../userdata/x'):
            with self.subTest(name=name):
                with zipfile.ZipFile(self.backup, 'w') as archive:
                    archive.writestr('addons/', '')
                    archive.writestr(name, '')
                tools.restore_backup()
                self.shutdown.assert_not_called()
                self.assertEqual((self.profile / 'settings.xml').read_text(), 'original')

    def test_addon_copy_failure_preserves_profile(self):
        tools.make_backup()
        (self.profile / 'settings.xml').write_text('keep')
        with patch.object(tools.shutil, 'copytree', side_effect=OSError('full')):
            tools.restore_backup()
        self.assertEqual((self.profile / 'settings.xml').read_text(), 'keep')
        self.shutdown.assert_not_called()

    def test_failed_zip_preserves_old_backup(self):
        self.backup.write_bytes(b'previous')
        with patch.object(zipfile.ZipFile, 'write', side_effect=OSError('full')):
            tools.make_backup()
        self.assertEqual(self.backup.read_bytes(), b'previous')

    def test_legacy_cache_preserves_other_settings(self):
        path = self.profile / 'advancedsettings.xml'
        path.write_text('<advancedsettings><cache><other/></cache><epg/><video/></advancedsettings>')
        buffer_settings._write_cache(str(path), 512)
        root = ET.parse(path).getroot()
        self.assertEqual(root.findtext('cache/memorysize'), '512')
        for tag in ('cache/other', 'epg', 'video'):
            self.assertIsNotNone(root.find(tag))

    def test_invalid_xml_is_untouched(self):
        path = self.profile / 'advancedsettings.xml'
        path.write_text('<broken')
        with self.assertRaises(ET.ParseError):
            buffer_settings._write_cache(str(path), 1)
        self.assertEqual(path.read_text(), '<broken')

    def test_buffer_cancel_and_invalid_input(self):
        self.dialog.yesnocustom.return_value = 2
        keyboard = xbmc.Keyboard.return_value
        for confirmed in (False, True):
            keyboard.isConfirmed.return_value = confirmed
            keyboard.getText.return_value = 'bad'
            buffer_settings._legacy_cache(self.dialog, 42)
            self.assertFalse((self.profile / 'advancedsettings.xml').exists())
            xbmc.executebuiltin.assert_not_called()

    def test_modern_cache_and_rollback(self):
        initial = {'filecache.buffermode': 4, 'filecache.readfactor': 200, 'filecache.memorysize': 20}
        current = initial.copy()

        def rpc(request):
            command = json.loads(request)
            params = command['params']
            if command['method'] == 'Settings.GetSettings':
                return json.dumps({'result': {'settings': [
                    {'id': key, 'value': value, 'options': [{'value': 64}, {'value': 128}]}
                    for key, value in current.items()]}})
            if fail and params['setting'] == 'filecache.readfactor':
                return '{"result":false}'
            current[params['setting']] = params['value']
            return '{"result":true}'

        self.dialog.yesnocustom.return_value = 1
        labels = {'System.BuildVersion': '21.2', 'System.FreeMemory': '300 MB'}
        with patch.object(xbmc, 'executeJSONRPC', side_effect=rpc), \
                patch.object(xbmc, 'getInfoLabel', side_effect=labels.get):
            fail = True
            buffer_settings.main()
            self.assertEqual(current, initial)
            fail = False
            buffer_settings.main()
        self.assertEqual(current, {'filecache.buffermode': 1, 'filecache.readfactor': 400,
                                   'filecache.memorysize': 64})
        xbmc.executebuiltin.assert_not_called()

    @patch('requests.get')
    def test_repo_status_and_repeated_runs(self, get):
        folder = self.home / 'addons/repository.sample'
        folder.mkdir()
        (folder / 'addon.xml').write_text(
            '<addon name="Test+1"><extension point="xbmc.addon.repository">'
            '<dir><info>https://example.test/a+b?a=1&amp;b=2</info></dir>'
            '<dir><info>https://example.test/b</info></dir></extension></addon>')
        response = MagicMock()
        response.__enter__.return_value.status_code = 404
        get.side_effect = [requests.Timeout(), response] * 2
        for _ in range(2):
            tools.repotest()
            output = self.dialog.textviewer.call_args.args[1]
            self.assertIn('Test+1 (1/2) = not available', output)
            self.assertIn('Test+1 (2/2) = 404', output)
        self.assertEqual(get.call_args_list[0].args[0], 'https://example.test/a+b?a=1&b=2')
        self.assertEqual(get.call_count, 4)

    def test_repo_bad_manifest(self):
        (self.home / 'addon.xml').write_text('<bad')
        self.assertEqual(repotest._indexes(self.home)[1], [])

    @patch('requests.get')
    def test_download(self, get):
        response = get.return_value.__enter__.return_value
        response.iter_content.return_value = [b'abc', b'd']
        response.headers = {}
        target = io.BytesIO()
        self.assertTrue(scripts._download('url', target))
        self.assertEqual(target.getvalue(), b'abcd')
        response.headers = {'content-length': '10'}
        with self.assertRaises(ValueError):
            scripts._download('url', io.BytesIO())
        self.progress.iscanceled.return_value = True
        self.assertFalse(scripts.get_packages())
        xbmc.executebuiltin.assert_not_called()
        self.progress.close.assert_called()

    @patch('requests.get')
    def test_http_failure(self, get):
        get.return_value.__enter__.return_value.raise_for_status.side_effect = requests.HTTPError('private')
        self.assertFalse(scripts.get_packages())
        self.assertNotIn('private', str(self.dialog.ok.call_args))
        xbmc.executebuiltin.assert_not_called()

    def test_settings_types_and_errors(self):
        with patch.object(xbmc, 'executeJSONRPC', return_value='{"result":false}') as rpc, \
                patch.object(tools, '_set_pvr_settings', side_effect=RuntimeError('missing')):
            tools.set_settings()
        params = [json.loads(call.args[0])['params'] for call in rpc.call_args_list]
        values = {item['setting']: item['value'] for item in params}
        self.assertIsInstance(values['videoplayer.seeksteps'], list)
        self.assertIs(values['filelists.showhidden'], True)
        self.assertIn('missing', self.dialog.ok.call_args.args[1])

    def test_manual_cleanup_removes_marker(self):
        marker = self.tools_dir / 'thumbnail_cleanup.marker'
        marker.write_text('true')
        folder = self.profile / 'Thumbnails'
        folder.mkdir()
        (folder / 'thumb.jpg').touch()
        tools.cleanthumbs()
        self.assertFalse(marker.exists())
        self.assertEqual(os.listdir(folder), [])

    def test_android_destination(self):
        xbmc.getCondVisibility.return_value = True
        self.assertEqual(tools._archive_destination('backup.zip'),
                         '/storage/emulated/0/Download/backup.zip')

    def test_restore_legacy_location(self):
        tools.make_backup()
        legacy = self.profile / 'backup.zip'
        self.backup.rename(legacy)
        tools.restore_backup()
        self.assertTrue(legacy.is_file())
        self.shutdown.assert_called_once()

    def test_damaged_build_leaves_existing_files(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as archive:
            archive.writestr('userdata/settings.xml', b'changed')
            archive.writestr('userdata/other.xml', b'intact')
        damaged = io.BytesIO(data.getvalue().replace(b'intact', b'broken'))
        with self.assertRaises(zipfile.BadZipFile):
            scripts.Unpacker().unpack(damaged, str(self.home))
        self.assertEqual((self.profile / 'settings.xml').read_text(), 'original')

    def test_disabled_pvr_instance_untouched(self):
        folder = self.profile / 'addon_data/pvr.iptvsimple'
        folder.mkdir()
        disabled = folder / 'instance-settings-1.xml'
        active = folder / 'instance-settings-2.xml'
        xml = '<settings><setting id="kodi_addon_instance_enabled">false</setting></settings>'
        disabled.write_text(xml)
        active.write_text('<settings/>')
        self.assertTrue(tools._set_pvr_settings())
        self.assertEqual(disabled.read_text(), xml)
        self.assertEqual(ET.parse(active).findtext("setting[@id='m3uCache']"), 'false')

    def test_catalogs(self):
        german = catalog('de_de')
        self.assertEqual(german.keys(), english.keys())
        for key, (source, translation) in german.items():
            self.assertEqual(source, english[key][0])
            self.assertEqual(re.findall(r'%[.0-9]*[sdf]', source),
                             re.findall(r'%[.0-9]*[sdf]', translation))
