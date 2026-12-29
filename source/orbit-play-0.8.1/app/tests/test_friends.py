"""Friends, end to end: this app against the real helper built for this computer (make test in ps5/)."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from unittest import mock

from orbit_play import friends, i18n
from orbit_play.controls import default_pad
from orbit_play.helper import PORT, FlowError, Helper
from orbit_play.service import Service
from orbit_play.storage import Store

TEST_PORT = int(os.environ.get('SF_TEST_PORT', '34180'))
HELPER = Path(__file__).resolve().parents[2] / f'ps5/build/helper-test-{TEST_PORT}'
PS5 = '192.168.0.42'


def here(host, token=''):
    made = Helper(host, token)
    made.via = ('127.0.0.1', TEST_PORT)
    return made


class PadTests(unittest.TestCase):
    def test_a_controller_becomes_the_ps5s(self):
        reading = {'buttons': ['south', 'dpad_up'], 'triggers': [1, .5], 'sticks': [[-1, 1], [0, 0]]}
        self.assertEqual(friends.pad_state(reading, default_pad()), [0x4010, 1, 255, 128, 128, 255, 128])
        self.assertEqual(friends.pad_state({'connected': False}, default_pad()), [0, 128, 128, 128, 128, 0, 0])

    def test_names(self):
        self.assertEqual(friends.player_name('  João   Batata '), 'João Batata')
        for bad in (None, '', 'a\x07b', 'x' * 25):
            self.assertEqual(friends.player_name(bad), '')


@unittest.skipUnless(HELPER.is_file(), 'run make test in ps5/ first')
class FriendsTests(unittest.TestCase):
    def setUp(self):
        i18n.set_language('en')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / 'ps5').mkdir()
        self.ps5 = subprocess.Popen([str(HELPER)], stdout=subprocess.PIPE, text=True, env={**os.environ, 'SF_TEST_ROOT': str(self.root / 'ps5'), 'SF_TEST_ACCOUNT_SETUP': '1'})
        self.code = re.search(r'\b(\d{6})\b', ''.join(self.ps5.stdout.readline() for _ in range(4)))[1]
        self.addCleanup(lambda: (self.ps5.terminate(), self.ps5.wait(5), self.ps5.stdout.close()))
        self.stoks, self.batata = self.app('stoks'), self.app('batata')

    def app(self, name):
        service = Service(Store(self.root / name), helper_factory=here, link_node=mock.Mock(running=lambda: False))
        service.reading = {'connected': False}
        service.probe = mock.Mock(read=lambda: dict(service.reading))
        self.addCleanup(service.close)
        return service

    def until(self, check, seconds=8):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if check():
                return
            time.sleep(.02)
        self.fail(f'did not happen: {self.batata.visit.snapshot()} {self.stoks.room.snapshot()}')

    def pad(self):
        path = self.root / 'ps5/pad-0'
        return path.read_text().split() if path.exists() else ['0', '0']

    def owner(self):
        try:
            self.stoks.find({'host': PS5})
        except FlowError:
            pass
        self.stoks.trust({'code': self.code})
        self.stoks.room.look()

    def come_in(self):
        self.owner()
        self.batata.start('friend_join', {'name': 'Batata', 'target': PS5})
        self.until(lambda: self.batata.visit.state['stage'] == 'waiting')
        self.stoks.room.look()
        person = self.stoks.room.people[0]
        self.assertEqual((person['name'], person['waiting']), ('Batata', True))
        self.stoks.start('room', {'id': person['id'], 'do': 'allow'})
        self.until(lambda: self.batata.visit.snapshot()['pad'] == 'live')
        return person['id']

    def test_a_whole_visit(self):
        number = self.come_in()
        self.batata.reading = {'connected': True, 'buttons': ['south'], 'triggers': [0, 0], 'sticks': [[1, 0], [0, 0]]}
        self.until(lambda: self.pad()[1:3] == ['4000', 'ff'] or self.pad()[1:3] == ['4000', '255'])
        self.batata.visit.keys.press_circle()
        self.until(lambda: self.pad()[1] == '6000')
        # The owner takes the controller and leaves the keyboard.
        self.stoks.start('room', {'id': number, 'do': 'permit-6'})
        self.until(lambda: self.pad()[1] == '2000')
        self.until(lambda: self.batata.visit.snapshot()['allowed'] == 6)
        self.batata.start('friend_leave', {})
        self.until(lambda: self.pad()[0] == '0' and self.batata.visit.state['stage'] == 'out')
        self.assertEqual(self.batata.visit.snapshot()['message'], '')
        self.stoks.room.look()
        self.assertEqual(self.stoks.room.people, [])
        # Remembered on this computer: the name and the address.
        again = self.batata.visit.snapshot()
        self.assertEqual((again['name'], again['last']), ('Batata', PS5))

    def test_removed_by_the_owner(self):
        number = self.come_in()
        self.stoks.start('room', {'id': number, 'do': 'remove'})
        self.until(lambda: self.batata.visit.state['stage'] == 'out')
        self.assertIn('taken out', self.batata.visit.snapshot()['message'])
        self.assertEqual(self.pad()[0], '0')

    def test_refused(self):
        self.owner()
        self.batata.start('friend_join', {'name': 'Batata', 'target': PS5})
        self.until(lambda: self.batata.visit.state['stage'] == 'waiting')
        self.stoks.room.look()
        self.stoks.start('room', {'id': self.stoks.room.people[0]['id'], 'do': 'remove'})
        self.until(lambda: self.batata.visit.state['stage'] == 'out')
        self.assertIn('did not let you in', self.batata.visit.snapshot()['message'])

    def test_giving_up_while_waiting(self):
        self.batata.start('friend_join', {'name': 'Batata', 'target': PS5})
        self.until(lambda: self.batata.visit.state['stage'] == 'waiting')
        self.batata.start('friend_leave', {})
        self.until(lambda: self.batata.visit.state['stage'] == 'out')
        self.owner()
        self.assertEqual(self.stoks.room.people, [])

    def test_what_is_typed_is_checked_first(self):
        for name, target, code in (('', PS5, 'friend_name'), ('B', '', 'friend_target'), ('B', '8.8.8.8', 'friend_target'), ('B', 'abc', 'friend_target'), ('B', 'http://x', 'friend_target')):
            with self.assertRaises(FlowError) as raised:
                self.batata.start('friend_join', {'name': name, 'target': target})
            self.assertEqual(raised.exception.code, code)
        self.assertEqual(self.batata.visit.state['stage'], 'out')

    def test_the_picture(self):
        """Pairs, streams and gives the controller to the player, which here is a stand-in."""
        engine = self.root / 'engine.py'
        engine.write_text(textwrap.dedent('''
            import json, sys, time
            sys.path.insert(0, %r)
            from orbit_play.friends import CODE, Channel, FriendSession
            request = json.loads(sys.stdin.readline() if len(sys.argv) < 2 else sys.stdin.read())
            if request['action'] == 'watch':
                print('UPVO_SCREEN:connection', flush=True); sys.exit(2)
            if request['action'] == 'register':
                print(json.dumps({'regist_key': 'k', 'morning': '00' * 16, 'host': request['host'], 'target': 'PS5_1', 'nickname': 'PS5'})); sys.exit()
            print('ORBIT_PLAY_CONNECTED', flush=True)
            friend, ended = request['friend'], []
            assert not request['settings']['keyboard'] and not request['settings']['power_off']
            class S:
                class cp_session: pass
            session = FriendSession(S(), Channel(friend['address'], friend['port'], friend['ticket'], lambda: ended.append(1)).start())
            session.pad.press_square(); session.keys.press_up(); session.mouse.set_right(32767, 0)
            session.pad.set_accelerometer(0, 0, 0)
            while not ended: time.sleep(.05)
        ''' % str(Path(__file__).resolve().parents[1])))
        number = self.come_in()
        with mock.patch('orbit_play.service.engine_command', lambda: [sys.executable, str(engine)]):
            self.batata.start('friend_picture', {})
            self.until(lambda: self.batata.visit.snapshot()['picture'] == 'open', 15)
            self.until(lambda: self.pad()[1] == '8010' and self.pad()[4] == '255')
            self.stoks.room.look()
            self.assertTrue(self.stoks.room.people[0]['watching'])
            # The picture is one at a time: the owner is told so, and the friend keeps it.
            with self.assertRaises(FlowError) as raised:
                self.stoks.helper.request('GET', '/v1/session')
            self.assertEqual(raised.exception.code, 'busy')
            self.stoks.start('room', {'id': number, 'do': 'permit-2'})
            self.until(lambda: self.pad()[1] == '10' and self.pad()[4] == '128')
            self.stoks.start('room', {'id': number, 'do': 'remove'})
            self.until(lambda: self.batata.visit.state['stage'] == 'out', 12)
        self.assertIn('taken out', self.batata.visit.snapshot()['message'])
        # Nothing of the friend's PS5 is mixed with this person's own.
        self.assertNotIn('registration', self.batata.saved)
        self.assertNotIn('host', self.batata.saved)

    def test_an_owner_playing_and_a_friend_with_only_the_controller(self):
        self.come_in()
        proof = self.stoks.helper.request('GET', '/v1/session')['proof']
        done = threading.Event()

        def renew():        # the test helper's lease lasts two seconds
            while not done.is_set():
                self.stoks.helper.request('POST', '/v1/session', proof=proof)
                done.wait(.5)
        owner = threading.Thread(target=renew)
        owner.start()
        self.addCleanup(lambda: (done.set(), owner.join()))
        engine = self.root / 'none.py'
        engine.write_text('import sys\nprint("UPVO_SCREEN:busy"); sys.exit(2)')
        with mock.patch('orbit_play.service.engine_command', lambda: [sys.executable, str(engine)]):
            self.batata.start('friend_picture', {})
            self.until(lambda: self.batata.visit.state['message'], 12)
        self.assertIn('streaming straight', self.batata.visit.state['message'])
        self.until(lambda: self.batata.visit.snapshot()['pad'] == 'live')

    def test_an_older_helper(self):
        class Old(Helper):
            def request(self, method, path, **values):
                if path.startswith('/v1/room'):
                    raise FlowError('locked', '')
                return super().request(method, path, **values)

        def old(host, token=''):
            made = Old(host, token)
            made.via = ('127.0.0.1', TEST_PORT)
            return made
        self.batata.helper_factory = old
        self.batata.start('friend_join', {'name': 'B', 'target': PS5})
        self.until(lambda: self.batata.visit.state['message'] and self.batata.visit.state['stage'] == 'out')
        self.assertIn('older', self.batata.visit.state['message'])

    def test_the_code_is_there_to_give(self):
        self.owner()
        self.until(lambda: (self.stoks.room.look(), self.stoks.room.code)[1])
        self.assertTrue(friends.CODE.fullmatch(self.stoks.room.code))
        self.stoks.start('room_screen', {'on': False})
        self.until(lambda: (self.stoks.room.look(), self.stoks.room.screen)[1] is False)



class FirewallTests(unittest.TestCase):
    def test_windows_is_asked_once_for_the_node_only(self):
        import ctypes
        Mock = mock.Mock
        from orbit_play import link
        shell = Mock(return_value=42)
        with mock.patch.object(ctypes, 'windll', Mock(shell32=Mock(ShellExecuteW=shell)), create=True):
            self.assertTrue(link.allow_through_firewall(r'C:\Jogos\Upvo remote\orbit-link-node.exe'))
            command = shell.call_args[0]
            self.assertEqual(command[1:3], ('runas', 'cmd.exe'))
            self.assertIn(r'program="C:\Jogos\Upvo remote\orbit-link-node.exe"', command[3])
            with self.assertRaises(ValueError):
                link.allow_through_firewall('C:\\a" & calc & "\\node.exe')
            shell.return_value = 5
            self.assertFalse(link.allow_through_firewall(r'C:\node.exe'))

    def test_a_photo_of_the_error_tells_the_networks(self):
        from orbit_play import link
        status = {'server': {'state': 'connected', 'public_endpoint': '203.0.113.9:5555'}, 'local_port': 41701, 'port_mapping': None,
                  'peers': [{'kind': 'ps5', 'online': True, 'path': 'none'}]}
        self.assertEqual(link.way(status), 'conn-SN-on-none')
        self.assertEqual(link.way({}), '?-?N-off-none')


if __name__ == '__main__':
    unittest.main()
