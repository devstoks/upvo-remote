"""The screen inside the app's own window: the helper built for this computer passes a real moving
picture on, and the hub's buttons are pressed as a person would. Needs PyAV and make test in ps5/."""
import fractions
import os
import struct
import time
import unittest
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    import av
    from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
    from PyQt6.QtGui import QKeyEvent, QMouseEvent
    from PyQt6.QtWidgets import QAbstractButton, QApplication
    from orbit_play.stage import ask_quality
except ImportError:
    av = None
from orbit_play import i18n
from test_friends import HELPER, FriendsTests as Base


def record(kind, data):
    return kind + struct.pack('>I', len(data)) + data


def moving(encoder='libx264', size='1280x720', seconds=2, kbps=6000):
    """A clip of a picture in motion, in the test helper's format, with one whole picture a second."""
    width, height = map(int, size.split('x'))
    graph = av.filter.Graph()
    source, sink = graph.add('testsrc2', f'size={size}:rate=60'), graph.add('buffersink')
    graph.link_nodes(source, graph.add('format', 'yuv420p'), sink).configure()
    video = av.CodecContext.create(encoder, 'w')
    video.width, video.height, video.pix_fmt, video.time_base, video.bit_rate = width, height, 'yuv420p', fractions.Fraction(1, 60), kbps * 1000
    video.gop_size, video.max_b_frames = 60, 0
    video.options = {'preset': 'ultrafast', 'tune': 'zerolatency', **({'x265-params': 'log-level=none:repeat-headers=1:open-gop=0'} if encoder == 'libx265' else {})}
    first = (b'\0\0\1\x65',) if encoder == 'libx264' else (b'\0\0\1\x26', b'\0\0\1\x28')
    out, header = [], None
    for number in range(60 * seconds):
        frame = graph.pull()
        frame.pts, frame.pict_type = number, 0
        for packet in video.encode(frame):
            data = bytes(packet)
            at = max(data.find(start) for start in first)
            if at >= 0:
                at -= data[at - 1:at] == b'\0'
                header, data = header or data[:at], data[at:]
            out.append(record(b'V', data))
    return record(b'I', struct.pack('>IB', 48000, 2)) + record(b'H', header) + b''.join(out)


def mouse(page, kind, at, button=Qt.MouseButton.NoButton):
    QCoreApplication.sendEvent(page, QMouseEvent(kind, QPointF(at), QPointF(page.mapToGlobal(at)), button, button, Qt.KeyboardModifier.NoModifier))


def press(page, at):
    mouse(page, QEvent.Type.MouseButtonPress, at, Qt.MouseButton.LeftButton)


@unittest.skipUnless(av and HELPER.is_file(), 'needs PyAV and make test in ps5/')
class StageTests(unittest.TestCase):
    app, pad, owner, come_in = Base.app, Base.pad, Base.owner, Base.come_in

    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(['test'])
        cls.qt.setStyle('Fusion')

    def setUp(self):
        from orbit_play.window import MainWindow
        Base.setUp(self)
        i18n.set_language('en')
        (self.root / 'ps5/screen').write_bytes(moving())
        self.window = MainWindow(self.batata)
        self.window.show()
        self.addCleanup(self.window.close)

    def until(self, check, seconds=12):
        """Lets the window work while it waits."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.qt.processEvents()
            if check():
                return
            time.sleep(.004)
        self.fail(f'did not happen: {self.batata.visit.snapshot()} {self.batata.view} {self.window.stage.player}')

    def key(self, key, down):
        kind = QEvent.Type.KeyPress if down else QEvent.Type.KeyRelease
        QCoreApplication.sendEvent(QApplication.focusWidget() or self.window, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier))

    def buttons(self):
        """What this person holds on the PS5: on the controller the screen brings, or on one of their own."""
        remote = self.root / 'ps5/pad-remote'
        return {self.pad()[1]} | ({remote.read_text().split()[0]} if remote.exists() else set())

    @property
    def page(self):
        return self.window.pages['stage']

    def see(self):
        self.come_in()
        self.until(lambda: self.window.screen == 'stage' and self.page.see.isVisible())
        self.page.see.click()
        self.until(lambda: self.window.stage.player is not None and self.window.stage.player.count > 30)

    def test_the_screen_opens_in_the_window_and_the_hub_works(self):
        self.see()
        stage, page = self.window.stage, self.page
        frame = stage.player.screen.frame
        self.assertEqual((frame.width(), frame.height()), (1280, 720))
        self.assertIs(stage.player.screen.window(), self.window)
        colours = {frame.pixelColor(x, 200).name() for x in range(0, 1280, 40)}
        self.assertGreater(len(colours), 5)
        # The keyboard plays, and pausing one's own controls lets everything go.
        self.window.activateWindow()
        self.until(lambda: QApplication.focusWidget() is stage.player.screen)
        self.key(Qt.Key.Key_Return, True)
        self.until(lambda: '4000' in self.buttons())
        page.pad.click()
        self.until(lambda: self.buttons() <= {'0'})
        self.key(Qt.Key.Key_Return, False)
        self.key(Qt.Key.Key_Return, True)
        self.until(lambda: not self.batata.view['controls'])
        self.assertLessEqual(self.buttons(), {'0'})
        self.key(Qt.Key.Key_Return, False)
        page.pad.click()
        self.key(Qt.Key.Key_Return, True)
        self.until(lambda: '4000' in self.buttons())
        self.key(Qt.Key.Key_Return, False)
        # Sound, and the whole screen and back.
        page.sound.click()
        self.assertTrue(stage.player.speaker.muted)
        page.wide.click()
        self.until(lambda: self.window.isFullScreen() and not self.window.rail.isVisible())
        self.assertEqual(stage.size(), self.window.size())
        count = stage.player.count
        self.until(lambda: stage.player.count > count + 20)
        # Only a small button stays over the game: moving the mouse opens nothing, and it opens the hub.
        self.assertTrue(page.opener.isVisible() and not page.hub.isVisible())
        mouse(page, QEvent.Type.MouseMove, QPoint(200, 300))
        self.assertFalse(page.hub.isVisible())
        page.opener.click()
        self.assertTrue(page.hub.isVisible())
        self.assertFalse(page.hub.geometry().intersects(page.opener.geometry()))
        press(page, page.rect().center())                       # elsewhere: it closes, and the game gets no click
        self.assertFalse(page.hub.isVisible())
        self.assertNotIn('4000', self.buttons())
        page.opener.click()
        page.tuck_away()
        self.assertFalse(page.hub.isVisible())
        page.opener.click()
        page.wide.click()
        self.until(lambda: not self.window.isFullScreen() and self.window.rail.isVisible() and page.hub.isVisible() and not page.opener.isVisible())
        # Another page and back: the same picture goes on, and keys type there instead.
        player = stage.player
        self.window.open('friends')
        self.assertFalse(stage.playing())
        self.window.open('stage')
        self.assertIs(stage.player, player)
        # Without the picture the controller stays; then it comes back.
        page.screen.click()
        self.until(lambda: stage.player is None and self.batata.visit.snapshot()['picture'] is None)
        self.assertEqual(self.batata.visit.state['stage'], 'in')
        self.until(lambda: self.batata.visit.snapshot()['pad'] == 'live' and page.see.isVisible() and page.typing is not None)
        self.key(Qt.Key.Key_Return, True)
        self.until(lambda: '4000' in self.buttons())
        self.key(Qt.Key.Key_Return, False)
        page.see.click()
        self.until(lambda: stage.player is not None and stage.player.count > 10)
        page.leave.click()
        self.until(lambda: self.batata.visit.state['stage'] == 'out' and self.window.screen == 'home')
        self.assertIsNone(stage.player)

    def test_a_language_change_keeps_the_picture(self):
        self.see()
        player = self.window.stage.player
        self.window.set_language('pt-BR')
        self.until(lambda: self.window.screen == 'settings')
        self.window.open('stage')
        count = player.count
        self.until(lambda: self.window.stage.player is player and player.count > count + 10 and player.screen.isVisible())
        i18n.set_language('en')

    def test_a_window_apart_and_back(self):
        self.see()
        self.page.apart.click()
        self.until(lambda: self.window.stage.player is None and self.batata.visit.snapshot()['picture'] == 'open', 25)
        self.assertTrue(self.batata.view['apart'])
        self.until(lambda: self.page.back.isVisible())
        self.page.back.click()
        self.until(lambda: self.window.stage.player is not None and self.window.stage.player.count > 10, 25)
        self.assertEqual(self.batata.visit.state['stage'], 'in')

    def test_a_better_picture_for_everyone_arrives_as_hevc(self):
        (self.root / 'ps5/screen-hevc').write_bytes(moving('libx265'))
        self.see()
        self.assertEqual(self.window.stage.player.details()[2], 'h264')
        self.stoks.start('room_quality', {'quality': 1})
        self.until(lambda: self.window.stage.player.details()[2] == 'hevc' and self.window.stage.player.screen.words == '', 20)
        self.stoks.room.look()
        self.assertEqual((self.stoks.room.picture['quality'], self.stoks.room.picture['hevc']), (1, True))
        # Sharper on this computer only.
        self.window.stage.player.set_sharp(True)
        count = self.window.stage.player.count
        self.until(lambda: self.window.stage.player.count > count + 30)
        self.assertTrue(self.window.stage.player.decoder.sharp)

    def test_a_lighter_picture_on_this_computer_only(self):
        self.see()
        player = self.window.stage.player
        ask_quality(self.window)
        next(made for made in self.window.sheet.findChildren(QAbstractButton) if made.text() == 'Light').click()
        self.until(lambda: player.screen.frame.height() == 540)
        self.assertEqual((player.screen.frame.width(), self.batata.view['light'], self.batata.view['sharp']), (960, True, False))
        self.stoks.room.look()
        self.assertEqual(self.stoks.room.picture['height'], 720)        # the PS5 goes on as it was
        next(made for made in self.window.sheet.findChildren(QAbstractButton) if made.text() == 'Same as the PS5').click()
        self.until(lambda: player.screen.frame.height() == 720)
        self.window.sheet.close()

    def test_closing_the_app_with_the_screen_open(self):
        self.see()
        began = time.monotonic()
        self.window.close()
        self.batata.close()
        self.assertLess(time.monotonic() - began, 7)
        self.assertIsNone(self.window.stage.player)



try:
    import chiaki_py
except Exception:
    chiaki_py = None


@unittest.skipUnless(av and chiaki_py and QApplication, 'needs the stream engine')
class OwnStreamTests(unittest.TestCase):
    """This PS5's own stream on the stage: the real engine and player, with a console that is only pictures."""
    until, setUpClass = StageTests.until, classmethod(StageTests.setUpClass.__func__)

    def setUp(self):
        import tempfile
        import numpy
        from orbit_play.service import Service
        from orbit_play.storage import Store
        from orbit_play.window import MainWindow
        i18n.set_language('en')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.batata = self.service = Service(Store(folder.name), link_node=mock.Mock(running=lambda: False))
        self.addCleanup(self.service.close)
        self.window = MainWindow(self.service)
        self.window.show()
        self.addCleanup(self.window.close)
        self.pressed = pressed = []
        self.made = made = []

        class Pictures(chiaki_py.Session):
            wait = False

            def __init__(self, *values, **named):
                super().__init__(*values, **named)
                made.append(self)
                self.on = False

            def connect(self):
                self.on = True
                while self.wait and self.on:
                    time.sleep(.02)
                if not self.on:
                    raise chiaki_py.session.SessionConnectError(chiaki_py.session.QuitReason.Stopped)

            def disconnect(self):
                self.on = False

            @property
            def is_active(self):
                return self.on

            def frames(self, max_fps=60, out=None):
                shade = 0
                while self.on:
                    shade = (shade + 1) % 200
                    yield numpy.full((720, 1280, 3), shade + 20, numpy.uint8)
                    time.sleep(1 / 60)
        self.Pictures = Pictures
        patch = mock.patch.object(chiaki_py, 'Session', Pictures)
        patch.start()
        self.addCleanup(patch.stop)

    def begin(self):
        from orbit_play.inner import InnerPlayer
        import json
        from orbit_play.settings import defaults
        with self.service.lock:
            self.service.busy = True
            self.service.state.update(stage='playing')
        player = InnerPlayer(self.window.stage)
        registration = {'host': '127.0.0.1', 'target': 'PS5_1', 'regist_key': '00' * 8, 'nickname': 'PS5', 'morning': '00' * 16}
        player.stdin.write(json.dumps({'action': 'stream', 'registration': registration, 'settings': {**defaults(), 'hardware_decoding': False}, 'language': 'en', 'state_dir': str(self.service.store.path)}) + '\n')
        return player

    def test_it_plays_in_the_window(self):
        player = self.begin()
        stage, page = self.window.stage, self.window.pages['stage']
        self.until(lambda: stage.player is not None and self.window.screen == 'stage', 20)
        self.assertEqual(next(iter(player.stdout)).strip(), 'ORBIT_PLAY_CONNECTED')
        video = stage.view.video
        self.until(lambda: video._image is not None and video.isVisible())
        self.assertIs(video.window(), self.window)
        self.until(lambda: page.screen.isEnabled())
        page.sound.click()
        self.until(lambda: not stage.sound())
        page.pad.click()
        self.assertFalse(stage.player.controller_thread.on)
        page.pad.click()
        self.assertTrue(stage.player.controller_thread.on)
        page.screen.click()                             # only hidden: the game goes on
        self.until(lambda: not video.isVisible() and page.see.isVisible())
        self.assertTrue(self.made[0].is_active)
        page.see.click()
        self.until(lambda: video.isVisible())
        page.wide.click()
        self.until(lambda: self.window.isFullScreen() and video.width() == self.window.width())
        page.wide.click()
        self.until(lambda: not self.window.isFullScreen())
        self.window.grab()
        player.terminate()
        self.until(lambda: player.poll() is not None)
        self.assertIsNone(stage.player)
        self.assertFalse(self.made[0].is_active)
        with self.service.lock:
            self.service.busy = False
            self.service.state.update(stage='ready')
        self.until(lambda: self.window.screen == 'home')

    def test_the_console_ending_it_is_the_end(self):
        player = self.begin()
        self.until(lambda: self.window.stage.player is not None, 20)
        self.made[0].disconnect()
        self.until(lambda: player.poll() is not None)
        self.assertEqual((player.returncode, self.window.stage.player), (0, None))

    def test_stopping_before_the_console_answers(self):
        self.Pictures.wait = True
        player = self.begin()
        self.until(lambda: self.made and self.made[0].on, 20)
        player.terminate()
        self.until(lambda: player.poll() is not None, 5)
        self.assertIsNone(self.window.stage.player)


if __name__ == '__main__':
    unittest.main()
