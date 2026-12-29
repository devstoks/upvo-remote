"""The native window, driven as a person would: clicks and keys on the real widgets, without a PS5."""
import os
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QPushButton
except ImportError:
    QApplication = None

from orbit_play import controls, i18n
from orbit_play.service import Service
from orbit_play.storage import Store


@unittest.skipIf(QApplication is None, 'PyQt6 is not installed')
class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(['test'])
        cls.app.setStyle('Fusion')

    def setUp(self):
        from orbit_play.window import MainWindow
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        i18n.set_language('en')
        self.service = Service(Store(folder.name), link_node=mock.Mock())
        self.addCleanup(self.service.close)
        self.service.probe = mock.Mock(read=lambda: {'connected': False})
        self.sent, real = [], self.service.start

        def start(action, values):
            self.sent.append((action, values))
            if action in ('settings', 'language', 'update_check', 'controller_open', 'controller_close'):
                real(action, values)
        self.service.start = start
        self.window = MainWindow(self.service)
        self.addCleanup(lambda: (self.window.close(), self.app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)))
        self.window.show()

    def state(self, **values):
        base = self.service.snapshot()
        self.service.snapshot = lambda: {**base, **values}
        self.window.refresh()
        QTest.qWait(10)

    def click(self, widget):
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
        QTest.qWait(5)

    def idle(self):
        for _ in range(200):
            if not self.service.busy:
                break
            time.sleep(.01)
        self.window.refresh()

    def named(self, parent, words):
        return next(b for b in parent.findChildren(QPushButton) if b.text() == words and b.isVisible())

    def test_start_playing_without_a_console_leads_to_its_address(self):
        self.click(self.window.pages['home'].play)
        page = self.window.pages['console']
        self.assertEqual(self.window.screen, 'console')
        self.click(page.find_button)
        self.assertTrue(page.host.fault.isVisible())
        self.assertNotIn('find', [action for action, _ in self.sent])
        QTest.keyClicks(page.host, '192.168.0.42')
        self.assertFalse(page.host.fault.isVisible())
        QTest.keyClick(page.host, Qt.Key.Key_Return)
        self.assertIn(('find', {'host': '192.168.0.42'}), self.sent)
        self.click(page.launch)
        self.assertEqual(self.sent[-1], ('launch', {'host': '192.168.0.42', 'manager_port': '8084', 'loader_port': '9021'}))

    def test_typing_survives_the_updates_of_the_state(self):
        self.window.open('console')
        page = self.window.pages['console']
        QTest.keyClicks(page.host, '10.0')
        self.window.refresh()
        self.assertEqual(page.host.text(), '10.0')

    def test_the_trust_code_takes_six_digits(self):
        self.window.open('console')
        self.state(stage='trust', host='192.168.0.42')
        page = self.window.pages['console']
        self.assertTrue(page.code_box.isVisible())
        self.assertFalse(page.find_box.isVisible())
        QTest.keyClicks(page.code, '12345')
        self.click(page.trust_button)
        self.assertNotIn('trust', [action for action, _ in self.sent])
        QTest.keyClicks(page.code, '6')
        self.click(page.trust_button)
        self.assertEqual(self.sent[-1], ('trust', {'code': '123456'}))

    def test_the_main_button_plays_and_stops(self):
        self.state(stage='ready', user='Ana')
        home = self.window.pages['home']
        self.click(home.play)
        self.assertEqual(self.sent[-1][0], 'play')
        self.state(stage='playing', busy=True, cancellable=True)
        self.assertEqual(self.window.screen, 'stage')           # it opened by itself
        self.window.open('home')
        self.assertEqual(home.play.text(), 'Stop playing')
        self.click(home.play)
        self.assertEqual(self.sent[-1][0], 'stop')

    def test_a_passcode_request_opens_its_field(self):
        self.state(stage='passcode', busy=True, cancellable=True)
        page = self.window.pages['console']
        self.assertEqual(self.window.screen, 'console')
        QTest.keyClicks(page.passcode, '1234')
        QTest.keyClick(page.passcode, Qt.Key.Key_Return)
        self.assertEqual(self.sent[-1], ('passcode', {'code': '1234'}))
        self.assertEqual(page.passcode.text(), '')

    def test_every_playback_setting_is_saved(self):
        self.window.open('playback')
        page = self.window.pages['playback']
        self.click(page.resolution.buttons[1080])
        self.click(page.codec.buttons['hevc'])
        self.click(page.rumble.buttons['strong'])
        page.bitrate.field.setText('50')
        before = dict(self.service.preferences)
        for box in page.switches.values():
            self.click(box)
        self.click(page.save)
        self.idle()
        saved = self.service.preferences
        self.assertEqual((saved['resolution'], saved['codec'], saved['rumble'], saved['bitrate']), (1080, 'hevc', 'strong', 50000))
        for key in page.switches:
            self.assertEqual(saved[key], not before[key], key)
        page.bitrate.field.setText('50.3')
        self.click(page.save)
        self.assertTrue(page.bitrate.field.fault.isVisible())
        self.assertEqual(self.service.preferences['bitrate'], 50000)

    def test_keys_are_captured_moved_and_saved(self):
        self.window.open('controls')
        page = self.window.pages['controls']
        QTest.qWait(320)
        page.start_capture('square', 0)
        QTest.qWait(10)
        QTest.keyClick(page.capture_button, Qt.Key.Key_F1)
        self.assertIsNotNone(page.capture)
        QTest.keyClick(page.capture_button, Qt.Key.Key_X)
        self.assertIsNone(page.capture)
        QTest.qWait(10)
        self.assertEqual((page.keymap['square'], page.keymap['triangle']), (['X'], []))
        self.assertIn('no longer', page.note.text())
        QTest.qWait(320)
        page.start_capture('triangle', 0)
        QTest.qWait(10)
        QTest.mouseClick(page.capture_button, Qt.MouseButton.RightButton)
        self.assertEqual(page.keymap['triangle'], ['MouseRight'])
        lamp, words, title, choice = page.pads['south']
        choice.setCurrentIndex(choice.findData('circle'))
        QTest.qWait(320)
        self.click(page.save)
        self.idle()
        self.assertEqual(self.service.preferences['keys']['square'], ['X'])
        self.assertEqual(self.service.preferences['pad']['south'], 'circle')
        self.assertEqual(page.note.text(), 'Controls saved for your next stream.')

    def test_every_key_the_player_takes_can_be_chosen(self):
        from orbit_play.inputs import qt_keys
        self.window.open('controls')
        page = self.window.pages['controls']
        for name in sorted(key for key in controls.KEY_NAMES if not key.startswith('Mouse')):
            page.keymap = {action: [] for action, _ in controls.ACTIONS}
            page.captured = 0
            page.start_capture('cross', 0)
            QTest.qWait(1)
            QTest.keyClick(page.capture_button or page, qt_keys(name)[0])
            self.assertEqual(page.keymap['cross'], [name])

    def test_local_mode_is_switched_on_from_the_first_screen(self):
        home = self.window.pages['home']
        self.click(home.local)
        self.assertEqual(self.sent[-1], ('local_mode', {'enabled': True}))
        self.state(local={'enabled': True, 'ms': 4, 'quality': 'excellent'})
        self.assertTrue(home.local.isChecked())
        self.assertEqual(home.local_state.text(), 'Excellent connection · 4 ms')
        self.window.open('settings')
        self.assertTrue(self.window.pages['settings'].local.box.isChecked())

    def test_the_name_is_in_the_corner_and_the_rail_halfway_down(self):
        from PyQt6.QtCore import QPoint
        for size in ((1180, 820), (880, 620), (1500, 940)):
            self.window.resize(*size)
            QTest.qWait(20)
            rail = self.window.nav['home'].parentWidget()
            middle = rail.mapTo(self.window, QPoint(0, rail.height() // 2)).y()
            self.assertLess(abs(middle - self.window.height() / 2), 6)
            at = self.window.mark.mapTo(self.window, QPoint(0, 0))
            self.assertEqual(at.x(), rail.mapTo(self.window, QPoint(0, 0)).x())
            self.assertLess(at.y() + self.window.mark.height(), rail.mapTo(self.window, QPoint(0, 0)).y())

    def test_the_controller_check_runs_only_on_its_screen(self):
        self.window.open('controls')
        self.window.open('home')
        self.assertEqual([action for action, _ in self.sent if action.startswith('controller')], ['controller_open', 'controller_close'])

    def test_a_saved_console_is_renamed_and_removed_after_asking(self):
        saved = {'host': '192.168.0.42', 'name': 'Living room', 'console_name': 'PS5-1', 'selected': True, 'paired': True, 'away': False}
        self.window.open('console')
        self.state(consoles=[saved])
        page = self.window.pages['console']
        self.click(self.named(page, 'Rename'))
        self.assertFalse(self.window.content.isEnabled())
        QTest.keyClicks(self.window.focusWidget(), '  Den ')
        self.click(self.named(self.window.sheet, 'Save name'))
        self.assertEqual(self.sent[-1], ('rename', {'host': '192.168.0.42', 'name': 'Den'}))
        self.click(self.named(page, 'Remove'))
        QTest.keyClick(self.window.sheet, Qt.Key.Key_Escape)
        self.assertEqual(self.sent[-1][0], 'rename')
        self.assertTrue(self.window.content.isEnabled())
        self.click(self.named(page, 'Remove'))
        self.click(self.named(self.window.sheet, 'Remove PS5'))
        self.assertEqual(self.sent[-1], ('remove', {'host': '192.168.0.42'}))

    def test_account_setup_needs_an_explicit_yes(self):
        self.window.open('console')
        self.state(stage='activation', user='Ana', preparation={'kind': 'prepare', 'new_identity': True})
        sheet = self.window.sheet
        self.click(sheet.confirm)
        self.assertNotIn('prepare', [action for action, _ in self.sent])
        self.click(sheet.findChild(type(self.window.pages['settings'].updates.box)))
        self.click(sheet.confirm)
        self.assertEqual(self.sent[-1], ('prepare', {'confirmed': True}))
        # Not asked again until the user starts a new review.
        self.window.refresh()
        self.assertIsNone(self.window.sheet)

    def test_a_running_helper_of_another_version_is_replaced_after_asking(self):
        self.window.open('console')
        self.state(host='192.168.0.42', error='version_mismatch', helper_version='0.7.0')
        page = self.window.pages['console']
        page.host.setText('192.168.0.42')
        self.click(page.launch)
        self.assertNotIn('replace', [action for action, _ in self.sent])
        self.click(self.window.sheet.confirm)
        self.assertEqual(self.sent[-1][0], 'replace')

    ROOM = {'available': True, 'people': [], 'screen': True, 'code': '', 'code_failed': False, 'viewers': 0}
    BATATA = {'id': 7, 'name': 'Batata', 'waiting': False, 'here': True, 'allowed': 7, 'watching': False, 'pad': 'live'}

    def test_a_friend_is_joined_by_name_and_address(self):
        self.click(self.window.pages['home'].visit)
        page = self.window.pages['friends']
        self.assertEqual(self.window.screen, 'friends')
        self.click(page.ask)
        self.assertTrue(page.name.fault.isVisible())
        QTest.keyClicks(page.name, 'Batata')
        QTest.keyClicks(page.target, '192.168.0.15')
        self.click(page.ask)
        self.assertEqual(self.sent[-1], ('friend_join', {'name': 'Batata', 'target': '192.168.0.15', 'again': False}))

    def test_a_request_opens_a_question_that_closes_once_answered(self):
        waiting = {**self.BATATA, 'waiting': True}
        self.window.open('playback')
        self.state(room={**self.ROOM, 'people': [waiting]})
        self.assertIsNotNone(self.window.sheet)
        self.click(self.named(self.window.sheet, 'Allow'))
        self.assertIn(('room', {'id': 7, 'do': 'allow'}), self.sent)
        self.window.refresh()
        self.assertIsNone(self.window.sheet)            # asked once
        self.state(room={**self.ROOM, 'people': [{**waiting, 'id': 8}]})
        self.assertIsNotNone(self.window.sheet)
        self.state(room=self.ROOM)                      # answered on the PS5
        self.assertIsNone(self.window.sheet)

    def test_each_permission_and_removal_from_a_friend(self):
        self.state(stage='ready', user='Ana', room={**self.ROOM, 'people': [self.BATATA]})
        home = self.window.pages['home']
        by_name = {b.accessibleName() or b.text(): b for b in home.people.findChildren(QPushButton)}
        self.click(by_name['Take the controller from Batata'])
        self.assertEqual(self.sent[-1], ('room', {'id': 7, 'do': 'permit-6'}))
        self.click(by_name['Take the mouse from Batata'])
        self.assertEqual(self.sent[-1], ('room', {'id': 7, 'do': 'permit-3'}))
        self.click(by_name['Remove'])
        self.assertEqual(self.sent[-1], ('room', {'id': 7, 'do': 'remove'}))
        self.state(stage='ready', user='Ana', room={**self.ROOM, 'people': [{**self.BATATA, 'allowed': 6}]})
        self.assertTrue(any(b.accessibleName() == 'Give Batata the controller' for b in home.people.findChildren(QPushButton)))

    def test_the_keyboard_plays_there_only_while_this_window_is_in_front(self):
        class Pressed(list):
            def __getattr__(self, name):
                return lambda *values: self.append((name, *values))
        pressed = self.service.visit.keys = Pressed()
        friend = {**self.service.snapshot()['friend'], 'stage': 'in', 'connected': True, 'pad': 'live', 'chosen': 'pad'}
        self.state(friend=friend)
        page = self.window.pages['stage']
        QTest.keyPress(self.window, Qt.Key.Key_Return)
        self.assertEqual(pressed[-1], ('press_cross',))
        QTest.keyRelease(self.window, Qt.Key.Key_Return)
        self.assertEqual(pressed[-1], ('release_cross',))
        QTest.keyClick(self.window, Qt.Key.Key_Escape)  # a button there, not a way out of here
        self.assertEqual(self.window.screen, 'stage')
        self.assertIn(('press_circle',), pressed)
        QTest.keyPress(self.window, Qt.Key.Key_Return)
        self.window.open('home')
        self.assertEqual(pressed[-1], ('release_cross',))
        self.assertIsNone(page.typing)

    def test_an_older_helper_is_replaced_from_here(self):
        self.state(stage='ready', user='Ana', host='192.168.0.42', room={**self.ROOM, 'available': False})
        self.click(self.named(self.window.pages['home'].people, 'Replace helper on PS5'))
        self.click(self.window.sheet.confirm)
        self.assertEqual(self.sent[-1], ('replace', {'host': '192.168.0.42'}))

    def test_an_invitation_shows_both_ways_in(self):
        self.state(stage='ready', user='Ana', host='192.168.0.42', room=self.ROOM)
        self.click(self.window.pages['home'].invite)
        self.state(stage='ready', host='192.168.0.42', room={**self.ROOM, 'code': 'ABCD-EFGH'})
        self.assertEqual(self.window.invite_code.text(), 'ABCD-EFGH')
        self.click(self.window.invite_copy)
        self.assertEqual(QApplication.clipboard().text(), 'ABCD-EFGH')

    def test_coming_in_asks_for_the_screen_or_the_controller_alone(self):
        friend = {**self.service.snapshot()['friend'], 'stage': 'in', 'connected': True, 'pad': 'live'}
        self.state(friend=friend)
        self.assertEqual(self.window.screen, 'stage')           # opened by itself
        page = self.window.pages['stage']
        self.assertTrue(page.see.isVisible() and page.only.isVisible())
        self.click(page.only)
        self.assertEqual(self.sent[-1][0], 'friend_pad')
        self.click(page.see)
        self.assertEqual(self.sent[-1][0], 'friend_picture')
        self.state(friend={**friend, 'chosen': 'pad'})
        self.assertFalse(page.only.isVisible())
        self.assertEqual(page.see.text(), 'Turn the screen on')
        self.click(page.leave)
        self.assertEqual(self.sent[-1][0], 'friend_leave')
        self.state(friend={**friend, 'stage': 'out'})
        self.assertEqual(self.window.screen, 'home')
        self.assertFalse(self.window.nav['stage'].isVisible())

    def test_the_owner_chooses_the_quality_for_everyone(self):
        picture = {'quality': 0, 'kbps': 3000, 'height': 720, 'hevc': False, 'live': False}
        self.window.open('friends')
        page = self.window.pages['friends']
        self.state(stage='ready', room=self.ROOM)
        self.assertFalse(page.quality_box.isVisible())          # an older helper has no choice of it
        self.state(stage='ready', room={**self.ROOM, 'picture': picture})
        self.click(page.quality.buttons[2])
        self.assertEqual(self.sent[-1], ('room_quality', {'quality': 2}))
        self.assertIn('1080p', page.quality_words.text())

    def test_updates_are_one_button(self):
        self.window.open('settings')
        page = self.window.pages['settings']
        self.click(page.look)
        self.assertEqual(self.sent[-1][0], 'update_look')
        self.state(update_seen='current')
        self.assertIn('latest version', page.look_note.text())
        self.state(update={'version': '9.0.0'}, self_update=True)
        self.click(page.look)
        self.assertEqual(self.sent[-1][0], 'update_app')

    def test_the_owner_shows_or_hides_the_screen(self):
        self.window.open('friends')
        page = self.window.pages['friends']
        self.state(stage='ready', room=self.ROOM)
        self.assertTrue(page.share.box.isChecked())
        self.click(page.share.box)
        self.assertEqual(self.sent[-1], ('room_screen', {'on': False}))

    def test_the_language_changes_the_open_window(self):
        for code, words in (('pt-BR', 'Conectar meu PS5'), ('ar', None), ('en', 'Connect my PS5')):
            self.window.open('settings')
            self.window.set_language(code)
            self.window.open('home')
            if words:
                self.assertEqual(self.window.pages['home'].play.text(), words)
            self.assertEqual(self.app.layoutDirection() == Qt.LayoutDirection.RightToLeft, code == 'ar')

    def test_every_screen_fits_in_every_language_at_the_smallest_size(self):
        self.window.resize(self.window.minimumSize())
        wide = []
        for code in i18n.CODES:
            self.window.open('settings')
            self.window.set_language(code)
            for screen in self.window.pages:
                self.window.open(screen)
                self.app.processEvents()
                area = self.window.stack.currentWidget()
                if screen == 'stage':
                    room = self.window.width() - area.minimumSizeHint().width() - self.window.rail.width() - 64
                    if room < 0:
                        wide.append((code, screen, -room))
                    continue
                if area.widget().width() > area.viewport().width() + 1:
                    wide.append((code, screen, area.widget().width() - area.viewport().width()))
        self.assertEqual(wide, [])

    def test_no_part_of_the_window_ever_shows_as_a_window_of_its_own(self):
        # A widget shown before it is placed flashes on the screen by itself.
        from PyQt6.QtCore import QObject
        seen = []

        class Watch(QObject):
            def eventFilter(self, watched, event):
                if event.type() == QEvent.Type.Show and watched.isWidgetType() and watched.isWindow():
                    seen.append(f'{type(watched).__name__} {watched.objectName()}')
                return False
        watch = Watch()
        self.app.installEventFilter(watch)
        try:
            self.window.set_language('pt-BR')
            for screen in self.window.pages:
                self.window.open(screen)
            self.state(stage='ready', user='Ana', consoles=[{'host': '192.168.0.42', 'selected': True, 'paired': True, 'away': False}],
                       link={'available': True, 'configured': True, 'route': 'home'}, games=[{'id': 'PPSA01234', 'name': 'Game'}])
            for screen in self.window.pages:
                self.window.open(screen)
            self.window.ask_remove({'host': '192.168.0.42'})
        finally:
            self.app.removeEventFilter(watch)
        self.assertEqual(seen, [])

    def test_nothing_of_a_browser_is_left(self):
        from orbit_play.runtime import ROOT
        self.assertFalse((ROOT / 'web').exists())
        for path in (ROOT / 'orbit_play').glob('*.py'):
            source = path.read_text(encoding='utf-8')
            for word in ('WebEngine', 'http.server', 'QWebView'):
                self.assertNotIn(word, source, path.name)


if __name__ == '__main__':
    unittest.main()
