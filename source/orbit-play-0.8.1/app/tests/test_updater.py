import hashlib
import io
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from unittest.mock import Mock, patch

from orbit_play import __version__, updater
from orbit_play.helper import FlowError
from orbit_play.service import Service
from orbit_play.storage import Store


def opener_for(files):
    """Serves `files` by their name at the end of the URL, recording each request."""
    calls = []
    def opener(url, timeout=30):
        calls.append(url)
        name = url.rsplit('/', 1)[1]
        if name not in files:
            raise OSError('not found')
        return io.BytesIO(files[name])
    opener.calls = calls
    return opener


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_each_computer_gets_its_own_package(self):
        self.assertEqual(updater.package_tag('darwin', 'arm64'), 'macos-arm64')
        self.assertIsNone(updater.package_tag('darwin', 'x86_64'))  # no Intel Mac build yet
        self.assertEqual(updater.package_tag('win32', 'AMD64'), 'windows-x64')
        self.assertEqual(updater.package_tag('win32', 'ARM64'), 'windows-x64')
        self.assertEqual(updater.package_tag('linux', 'x86_64'), 'linux-x64')
        self.assertEqual(updater.package_tag('linux', 'aarch64'), 'linux-arm64')
        self.assertEqual(updater.package_name('0.6.0', 'macos-arm64'), 'UPVORemote-0.6.0-macos-arm64.zip')
        self.assertEqual(updater.package_name('0.6.0', 'windows-x64'), 'UPVORemote-0.6.0-windows-x64.zip')
        self.assertEqual(updater.package_name('0.6.0', 'linux-arm64'), 'UPVORemote-0.6.0-linux-arm64.AppImage')

    def test_only_a_release_copy_it_can_replace_updates_itself(self):
        app = self.root / 'Upvo remote.app'
        (app / 'Contents/MacOS').mkdir(parents=True)
        executable = app / 'Contents/MacOS/UPVORemote'
        self.assertIsNone(updater.install_target(False, executable, 'darwin'))
        self.assertEqual(updater.install_target(True, executable, 'darwin'), app)
        moved = self.root / 'AppTranslocation/X/Upvo remote.app/Contents/MacOS/UPVORemote'
        self.assertIsNone(updater.install_target(True, moved, 'darwin'))
        folder = self.root / 'Upvo remote'
        self.assertEqual(updater.install_target(True, folder / 'UPVORemote.exe', 'win32'), folder)
        self.assertIsNone(updater.install_target(True, folder / 'python.exe', 'win32'))
        image = self.root / 'UPVORemote-0.5.5-linux-x64.AppImage'
        image.write_bytes(b'image')
        self.assertEqual(updater.install_target(True, '/tmp/.mount/AppRun', 'linux', {'APPIMAGE': str(image)}), image)
        self.assertIsNone(updater.install_target(True, '/usr/bin/orbit', 'linux', {}))

    def release(self, version='0.6.0', name='UPVORemote-0.6.0-macos-arm64.zip', data=b'package'):
        listing = {'product': 'Upvo remote', 'version': version,
                   'artifacts': [{'file': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}]}
        return {'release.json': json.dumps(listing).encode(), name: data}

    def test_the_release_lists_the_size_and_checksum_it_must_match(self):
        files = self.release()
        opener = opener_for(files)
        self.assertEqual(updater.release_entry('0.6.0', 'UPVORemote-0.6.0-macos-arm64.zip', opener),
                         (7, hashlib.sha256(b'package').hexdigest()))
        self.assertEqual(opener.calls, ['https://github.com/devstoks/upvo-remote/releases/download/v0.6.0/release.json'])
        for bad in (self.release(version='0.6.1'), self.release(name='UPVORemote-0.6.0-linux-x64.AppImage'),
                    {'release.json': b'{"version": "0.6.0", "artifacts": [{"file": "UPVORemote-0.6.0-macos-arm64.zip", "bytes": 7, "sha256": "x"}]}'},
                    {'release.json': b'not json'}, {}):
            with self.subTest(bad=bad), self.assertRaises(FlowError) as error:
                updater.release_entry('0.6.0', 'UPVORemote-0.6.0-macos-arm64.zip', opener_for(bad))
            self.assertEqual(error.exception.code, 'update_failed')

    def test_only_a_download_matching_the_release_is_kept(self):
        name, data = 'UPVORemote-0.6.0-macos-arm64.zip', b'package' * 1000
        digest = hashlib.sha256(data).hexdigest()
        seen = []
        path = updater.download('0.6.0', name, len(data), digest, self.root / 'updates',
                                lambda done, total: seen.append((done, total)), opener=opener_for({name: data}))
        self.assertEqual(path.read_bytes(), data)
        self.assertEqual(seen[-1], (len(data), len(data)))
        for size, sha256 in ((len(data), '0' * 64), (len(data) - 1, digest), (len(data) + 1, digest)):
            path.unlink(missing_ok=True)
            with self.subTest(size=size), self.assertRaises(FlowError) as error:
                updater.download('0.6.0', name, size, sha256, self.root / 'updates', opener=opener_for({name: data}))
            self.assertEqual(error.exception.code, 'update_failed')
            self.assertEqual(list((self.root / 'updates').iterdir()), [])
        with self.assertRaises(FlowError) as error:
            updater.download('0.6.0', name, len(data), digest, self.root / 'updates', cancelled=lambda: True,
                             opener=opener_for({name: data}))
        self.assertEqual(error.exception.code, 'cancelled')
        self.assertEqual(list((self.root / 'updates').iterdir()), [])

    def test_the_windows_package_unpacks_beside_the_app_and_never_outside_it(self):
        target = self.root / 'Upvo remote'
        target.mkdir()
        package = self.root / 'new.zip'
        with zipfile.ZipFile(package, 'w') as archive:
            archive.writestr('Upvo remote/UPVORemote.exe', b'new')
            archive.writestr('Upvo remote/_internal/data', b'data')
        staged = updater.stage_windows(package, target)
        self.assertEqual(staged, self.root / '.Upvo remote.update/Upvo remote')
        self.assertEqual((staged / 'UPVORemote.exe').read_bytes(), b'new')
        with zipfile.ZipFile(package, 'w') as archive:
            archive.writestr('Upvo remote/UPVORemote.exe', b'new')
            archive.writestr('../escape', b'bad')
        with self.assertRaises(FlowError):
            updater.stage_windows(package, target)
        self.assertFalse((self.root.parent / 'escape').exists())
        self.assertFalse((self.root / '.Upvo remote.update').exists())

    @unittest.skipIf(os.name == 'nt', 'POSIX swap scripts')
    def test_after_the_app_quits_the_new_copy_takes_its_place_and_starts(self):
        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
        opened = self.root / 'opened'
        (bin_dir / 'open').write_text(f'#!/bin/sh\necho "$1" > "{opened}"\n')
        (bin_dir / 'open').chmod(0o755)
        exited = subprocess.Popen([sys.executable, '-c', 'pass']); exited.wait()
        target, staged = self.root / 'Upvo remote.app', self.root / '.Upvo remote.app.update'
        (target / 'Contents').mkdir(parents=True); (target / 'Contents/old').write_text('old')
        (staged / 'Contents').mkdir(parents=True); (staged / 'Contents/new').write_text('new')
        with patch.dict(os.environ, {'PATH': f'{bin_dir}:/bin:/usr/bin'}):
            updater.finish(staged, target, self.root, 'darwin', exited.pid)
            self.wait_for(opened)
        self.assertEqual(opened.read_text().strip(), str(target))
        self.assertTrue((target / 'Contents/new').exists() and not (target / 'Contents/old').exists())
        self.assertFalse(staged.exists() or (self.root / '.Upvo remote.app.old').exists())
        self.assertFalse((self.root / 'swap.sh').exists())

        started = self.root / 'started'
        image = self.root / 'UPVORemote.AppImage'
        image.write_text('old'); image.chmod(0o755)
        new = self.root / '.UPVORemote.AppImage.update'
        new.write_text(f'#!/bin/sh\necho new > "{started}"\n'); new.chmod(0o755)
        updater.finish(new, image, self.root, 'linux', exited.pid)
        self.wait_for(started)
        self.assertIn('echo new', image.read_text())
        self.assertFalse(new.exists())

    @unittest.skipUnless(shutil.which('pwsh') or shutil.which('powershell'), 'needs PowerShell')
    def test_the_windows_folder_is_swapped_with_its_programs_still_open(self):
        shell = shutil.which('powershell') or shutil.which('pwsh')
        target, staging = self.root / 'Meus jogos/Upvo remote', self.root / 'Meus jogos/.Upvo remote.update'
        left, started = self.root / 'Meus jogos/.Upvo remote.old', self.root / 'started'
        for folder, text in ((target, 'old'), (staging / 'Upvo remote', 'new'), (left, 'older')):
            folder.mkdir(parents=True)
            (folder / 'UPVORemote.exe').write_text(f'#!/bin/sh\necho {text} > "{started}"\n')
            (folder / 'UPVORemote.exe').chmod(0o755)
        (target / 'node.exe').write_bytes(Path('/bin/sleep').read_bytes())
        (target / 'node.exe').chmod(0o755)
        held = subprocess.Popen([str(target / 'node.exe'), '60'], cwd=target)
        self.addCleanup(held.kill)
        exited = subprocess.Popen(['true']); exited.wait()
        real = subprocess.Popen
        def run(command, **options):
            self.assertEqual(options['cwd'], str(self.root))        # never the folder that is replaced
            options.pop('creationflags', None)
            return real([shell, *command[1:]], **options)
        with patch.object(updater.subprocess, 'Popen', run), patch.object(updater, 'detached', dict):
            updater.finish(staging / 'Upvo remote', target, self.root, 'win32', exited.pid, '9.9.9')
        deadline = time.monotonic() + 60
        while not started.exists() and time.monotonic() < deadline:
            time.sleep(.1)
        self.assertEqual(started.read_text().strip(), 'new')
        self.assertIsNotNone(held.wait(5))
        self.assertFalse(left.exists() or staging.exists())

    def wait_for(self, path):
        deadline = time.monotonic() + 10
        while not path.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(path.exists(), f'{path.name} was not written')

    @unittest.skipIf(os.name == 'nt', 'Mac tools')
    def test_the_mac_app_is_unpacked_beside_this_one_and_checked(self):
        app = self.root / 'package/Upvo remote.app'
        (app / 'Contents/MacOS').mkdir(parents=True)
        shutil.copy('/usr/bin/true', app / 'Contents/MacOS/UPVORemote')
        (app / 'Contents/Info.plist').write_bytes(plistlib.dumps({
            'CFBundleExecutable': 'UPVORemote', 'CFBundleIdentifier': 'io.github.devstoks.upvoremote.test',
            'CFBundleShortVersionString': '0.6.0', 'CFBundlePackageType': 'APPL'}))
        (app / 'Contents/link').symlink_to('MacOS')
        path = os.environ['PATH']
        if sys.platform == 'darwin':
            subprocess.run(['codesign', '--force', '--sign', '-', str(app)], check=True, capture_output=True)
        else:
            # Stand-ins for the Mac's own tools
            tools = self.root / 'tools'
            tools.mkdir()
            (tools / 'ditto').write_text('#!/bin/sh\nexec unzip -q "$3" -d "$4"\n')
            (tools / 'codesign').write_text('#!/bin/sh\nexit 0\n')
            for tool in tools.iterdir():
                tool.chmod(0o755)
            path = f'{tools}:{path}'
        package = self.root / 'new.zip'
        subprocess.run(['zip', '-qry', str(package), 'Upvo remote.app'], check=True, cwd=app.parent)
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, {'PATH': path}).start()
        target = self.root / 'Applications/Upvo remote.app'
        target.mkdir(parents=True)
        staged = updater.stage_macos(package, target, '0.6.0')
        self.assertEqual(staged, self.root / 'Applications/.Upvo remote.app.update')
        self.assertTrue((staged / 'Contents/MacOS/UPVORemote').is_file() and (staged / 'Contents/link').is_symlink())
        with self.assertRaises(FlowError):
            updater.stage_macos(package, target, '0.6.1')  # another version than the release says
        self.assertFalse(staged.exists())
        package.write_bytes(b'not a package')
        with self.assertRaises(FlowError):
            updater.stage_macos(package, target, '0.6.0')
        self.assertEqual([path.name for path in target.parent.iterdir()], ['Upvo remote.app'])


class ServiceUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.service = Service(Store(self.temp.name), latest_release=lambda: '99.0.0', clock=lambda: 10 ** 9)
        self.service.check_updates()

    def tearDown(self):
        self.temp.cleanup()

    def test_a_copy_that_cant_replace_itself_sends_people_to_the_release_page(self):
        self.service.update_target = None
        self.assertFalse(self.service.snapshot()['self_update'])
        with self.assertRaises(FlowError) as error:
            self.service.update_app({})
        self.assertEqual(error.exception.code, 'update_unavailable')

    def test_a_verified_update_is_installed_then_the_app_restarts(self):
        target = Path(self.temp.name) / 'Upvo remote.app'
        self.service.update_target, self.service.quit_app = target, Mock()
        package = Path(self.temp.name) / 'package'
        messages = []
        def download(version, name, size, sha256, folder, progress, cancelled):
            progress(size // 2, size)
            messages.append(self.service.snapshot()['message'])
            package.write_bytes(b'x')
            return package
        stage = {'darwin': 'stage_macos', 'win32': 'stage_windows'}.get(sys.platform, 'stage_linux')
        with patch.object(updater, 'package_tag', return_value='macos-arm64'), \
                patch.object(updater, 'release_entry', return_value=(100, 'a' * 64)) as entry, \
                patch.object(updater, 'download', side_effect=download), \
                patch.object(updater, stage, return_value=Path('staged')) as staged, \
                patch.object(updater, 'finish') as finish:
            self.service.update_app({})
        entry.assert_called_once_with('99.0.0', 'UPVORemote-99.0.0-macos-arm64.zip')
        self.assertEqual(messages, ['Downloading Upvo remote 99.0.0… 50%'])
        staged.assert_called_once()
        finish.assert_called_once_with(Path('staged'), target, Path(self.temp.name) / 'updates', version='99.0.0')
        self.service.quit_app.assert_called_once()
        self.assertFalse(package.exists())
        self.assertFalse(self.service.updating)

    def test_a_failed_update_keeps_the_app_running(self):
        self.service.update_target, self.service.quit_app = Path(self.temp.name) / 'Upvo remote.app', Mock()
        with patch.object(updater, 'package_tag', return_value='macos-arm64'), \
                patch.object(updater, 'release_entry', side_effect=FlowError('update_failed', 'no package')), \
                self.assertRaises(FlowError):
            self.service.update_app({})
        self.service.quit_app.assert_not_called()
        self.assertFalse(self.service.updating)


if __name__ == '__main__':
    unittest.main()
