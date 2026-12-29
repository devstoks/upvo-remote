"""Friends joining: asking, approval on the PS5, their controller, permissions and removal."""
import http.client
import json
from pathlib import Path
import re
import signal
import socket
import struct
import time
import unittest

import test_helper
from test_helper import PORT

CROSS, CIRCLE = 0x4000, 0x2000


class Friend:
    def __init__(self, ticket):
        self.socket = socket.create_connection(('127.0.0.1', PORT), timeout=5)
        self.socket.sendall(f'POST /v1/room/play HTTP/1.1\r\nHost: x\r\nX-Orbit-Play-Client: 1\r\nAuthorization: Bearer {ticket}\r\n\r\n'.encode())
        head = b''
        while b'\r\n\r\n' not in head:
            got = self.socket.recv(1)
            if not got:
                break
            head += got
        self.head = head.decode()

    def send(self, buttons=0, source=0, lx=128, ly=128, rx=128, ry=128, l2=0, r2=0):
        self.socket.sendall(b'U' + bytes([source]) + struct.pack('<I', buttons) + bytes([lx, ly, rx, ry, l2, r2]))

    def told(self):
        """The newest word from the PS5, or None once the connection ended."""
        data = b''
        while len(data) < 4:
            got = self.socket.recv(4 - len(data))
            if not got:
                return None
            data += got
        return tuple(data[1:])


class RoomTests(unittest.TestCase):
    setUp, launch, tearDown, request, unlock, start_pair = (
        getattr(test_helper.HelperTests, name) for name in ('setUp', 'launch', 'tearDown', 'request', 'unlock', 'start_pair'))

    def ask(self, name='Batata'):
        time.sleep(.55)
        return self.request('POST', '/v1/room/ask', {'X-Upvo-Name': name})

    def ticket(self, name='Batata'):
        status, data = self.ask(name)
        self.assertEqual(status, 200, data)
        return data['ticket']

    def me(self, ticket):
        return self.request('GET', '/v1/room/me', {'Authorization': 'Bearer ' + ticket})

    def page(self, path='/', method='GET', headers=None):
        c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=5)
        c.request(method, path, headers=headers or {})
        r = c.getresponse()
        body = r.read().decode()
        c.close()
        return r.status, body

    def pad(self, slot=0):
        path = Path(self.temp.name) / f'pad-{slot}'
        return path.read_text().split() if path.exists() else None

    def until(self, check, seconds=4):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if check():
                return
            time.sleep(.02)
        self.fail('did not happen in time')

    def inside(self, name='Batata'):
        ticket = self.ticket(name)
        number = self.me(ticket)[1]['id']
        self.assertEqual(self.page(f'/friends/{number}/allow', 'POST')[0], 200)
        return ticket, number

    def test_someone_must_say_yes_on_the_ps5(self):
        ticket = self.ticket()
        self.assertIn('Batata wants to join', self.process.stdout.readline())
        status, me = self.me(ticket)
        self.assertEqual((status, me['state'], me['name']), (200, 'waiting', 'Batata'))
        for path in ('/v1/status', '/v1/session', '/v1/room', '/v1/games', '/v1/log'):
            self.assertEqual(self.request('GET', path, {'Authorization': 'Bearer ' + ticket})[0], 403, path)
        self.assertNotIn('101', Friend(ticket).head.split('\r\n')[0])
        # The console's own page shows the question first, with the answer one press away.
        for path in ('/', '/friends'):
            body = self.page(path)[1]
            self.assertIn('Batata', body)
            self.assertRegex(body, rf"action='/friends/{me['id']}/allow'><button type='submit' autofocus>Allow")
        self.page(f"/friends/{me['id']}/allow", 'POST')
        self.assertEqual(self.me(ticket)[1]['state'], 'in')
        self.assertIn('Trust your computer', self.page('/')[1])

    def test_only_the_console_page_or_an_owner_answers(self):
        ticket = self.ticket()
        number = self.me(ticket)[1]['id']
        order = f'/friends/{number}/allow'
        self.assertEqual(self.page(order, 'POST', {'Origin': 'http://evil.example'})[0], 403)
        self.assertNotEqual(self.page(order, 'POST', {'Host': 'evil.example'})[0], 200)
        self.assertIn(self.request('POST', f'/v1/room/{number}/allow', {'Authorization': 'Bearer ' + ticket})[0], (401, 403))
        self.assertEqual(self.request('POST', f'/v1/room/{number}/allow')[0], 401)
        self.assertEqual(self.me(ticket)[1]['state'], 'waiting')
        owner = self.unlock()
        self.assertEqual(self.request('POST', f'/v1/room/{number}/allow', owner)[0], 200)
        self.assertEqual([(p['name'], p['state']) for p in self.request('GET', '/v1/room', owner)[1]['people']], [('Batata', 'in')])
        for order in ('0/allow', '-1/allow', '99/allow', f'{number}/permit-8', f'{number}/x', 'x/allow'):
            self.assertEqual(self.request('POST', '/v1/room/' + order, owner)[0], 409, order)

    def test_a_friend_opens_nothing_but_the_picture(self):
        ticket, _ = self.inside()
        friend = {'Authorization': 'Bearer ' + ticket}
        self.assertEqual(self.request('GET', '/v1/status', friend)[0], 200)
        for method, path in (('GET', '/v1/log'), ('GET', '/v1/link'), ('POST', '/v1/link/key'), ('POST', '/v1/link/invite'), ('POST', '/v1/trust/key'),
                             ('POST', '/v1/trust/forget'), ('POST', '/v1/power/off'), ('POST', '/v1/quit'), ('GET', '/v1/games'), ('GET', '/v1/room'),
                             ('GET', '/v1/prepare'), ('POST', '/v1/prepare'), ('POST', '/v1/restore'), ('POST', '/v1/room/1/permit-7')):
            self.assertEqual(self.request(method, path, friend)[0], 403, path)

    def test_a_controller_of_their_own(self):
        ticket, _ = self.inside()
        friend = Friend(ticket)
        self.assertIn('101', friend.head)
        self.until(lambda: self.pad() and self.pad()[0] == '1')
        friend.send(CROSS, lx=0, l2=200)
        self.until(lambda: self.pad()[1:3] == ['4000', '0'] and self.pad()[6] == '200')
        friend.send(CIRCLE, source=1)       # the keyboard adds to the controller
        self.until(lambda: self.pad()[1] == '6000')
        friend.send(0xffffffff)             # only buttons a controller has
        self.until(lambda: self.pad()[1] == '11ffff')
        self.until(lambda: friend.told() == (7, 1, 0))

    def test_permissions_are_kept_by_the_ps5(self):
        ticket, number = self.inside()
        owner, friend = self.unlock(), Friend(ticket)
        self.until(lambda: self.pad() and self.pad()[0] == '1')
        friend.send(CROSS)
        friend.send(CIRCLE, source=1)
        self.until(lambda: self.pad()[1] == '6000')
        self.request('POST', f'/v1/room/{number}/permit-1', owner)
        self.until(lambda: self.pad()[1] == '4000')
        self.page(f'/friends/{number}/permit-0', 'POST')
        self.until(lambda: self.pad()[:2] == ['1', '0'])
        friend.send(CROSS | CIRCLE)
        time.sleep(.2)
        self.assertEqual(self.pad()[1], '0')
        self.until(lambda: friend.told()[0] == 0)
        self.assertIn('Watching only', self.page('/friends')[1])
        self.page(f'/friends/{number}/permit-7', 'POST')
        self.until(lambda: self.pad()[1] == '6000')

    def test_removal_ends_everything_at_once(self):
        ticket, number = self.inside()
        auth, friend = {'Authorization': 'Bearer ' + ticket}, Friend(ticket)
        self.until(lambda: self.pad() and self.pad()[0] == '1')
        proof = self.request('GET', '/v1/session', auth)[1]['proof']
        self.assertEqual(self.request('POST', '/v1/session', {**auth, 'X-Orbit-Play-Review': proof})[0], 200)
        gate = Path(self.temp.name) / 'link-remote-play'
        self.until(lambda: gate.read_text() == '1')
        self.assertIn('Playing with the picture', self.page('/friends')[1])
        self.page(f'/friends/{number}/remove', 'POST')
        self.until(lambda: self.pad()[0] == '0')
        self.until(lambda: gate.read_text() == '0')
        self.until(lambda: friend.told() is None)
        self.assertEqual(self.me(ticket), (404, {'code': 'room_gone'}))
        self.assertEqual(self.request('POST', '/v1/session', {**auth, 'X-Orbit-Play-Review': proof})[0], 401)
        self.assertEqual(self.ask()[1]['code'], 'room_wait')
        self.assertEqual(self.ask('Outra')[0], 200)
        # The stream slot is free again for the owner.
        self.until(lambda: self.request('GET', '/v1/session', self.unlock())[0] == 200)

    def test_three_friends_play_at_once(self):
        friends = [Friend(self.inside(name)[0]) for name in ('A', 'B', 'C')]
        for slot, buttons in enumerate((0x10, 0x20, 0x40)):
            friends[slot].send(buttons)
        self.until(lambda: sorted(self.pad(slot)[1] for slot in range(3) if self.pad(slot)) == ['10', '20', '40'])
        number = self.me(self.ticket('D'))[1]['id']
        self.assertEqual(self.request('POST', f'/v1/room/{number}/allow', self.unlock())[0], 409)

    def test_a_lost_connection_lets_go_and_comes_back(self):
        ticket, _ = self.inside()
        friend = Friend(ticket)
        self.until(lambda: self.pad() and self.pad()[0] == '1')
        friend.send(CROSS)
        self.until(lambda: self.pad()[1] == '4000')
        friend.socket.close()
        self.until(lambda: self.pad()[:2] == ['1', '0'])
        again = Friend(ticket)
        again.send(CIRCLE)
        self.until(lambda: self.pad()[:2] == ['1', '2000'])
        again.socket.close()
        self.until(lambda: self.pad()[0] == '0')
        self.assertEqual(self.me(ticket)[1]['state'], 'in')

    def test_a_silent_friend_stops_pressing(self):
        friend = Friend(self.inside()[0])
        self.until(lambda: self.pad() and self.pad()[0] == '1')
        friend.send(CROSS)
        self.until(lambda: self.pad()[1] == '4000')
        self.until(lambda: self.pad()[1] == '0')

    def test_garbage_ends_the_connection(self):
        ticket, _ = self.inside()
        for junk in (b'X' * 12, b'U\x09' + b'\0' * 10):
            friend = Friend(ticket)
            friend.socket.sendall(junk)
            self.until(lambda: friend.told() is None)
        self.assertEqual(self.request('GET', '/v1/health')[0], 200)

    def test_a_request_nobody_waits_for_goes_away(self):
        ticket = self.ticket()
        self.until(lambda: 'Batata' not in self.page('/friends')[1], 6)
        self.assertEqual(self.me(ticket)[0], 404)

    def test_names(self):
        for bad in ('', '%20', 'a%0Ab', '%FF', '%C3', 'x' * 25, '%E2%80%AE', '%zz', '%ED%A0%80'):
            self.assertEqual(self.ask(bad)[1].get('code'), 'room_name', bad)
        self.ticket('Jo%C3%A3o%20%3Cb%3E%22')
        body = self.page('/friends')[1]
        self.assertIn('João &lt;b&gt;&quot;', body)
        self.assertEqual(self.request('GET', '/v1/room', self.unlock())[1]['people'][0]['name'], 'João <b>"')

    def test_leaving(self):
        ticket, _ = self.inside()
        friend = Friend(ticket)
        self.until(lambda: self.pad() and self.pad()[0] == '1')
        self.assertEqual(self.request('POST', '/v1/room/leave', {'Authorization': 'Bearer ' + ticket})[0], 200)
        self.until(lambda: self.pad()[0] == '0')
        self.assertEqual(self.ask()[0], 200)

    def test_a_pad_the_ps5_refuses_is_said(self):
        self.process.terminate(); self.process.wait(timeout=5); self.process.stdout.close()
        self.launch(SF_TEST_PAD_FAIL='1')
        friend = Friend(self.inside()[0])
        self.until(lambda: friend.told() == (7, 2, 5))
        self.assertIn('did not accept this controller', self.page('/friends')[1])

    def test_the_friend_code_is_always_at_hand(self):
        self.until(lambda: 'ABCD-EFGH' in self.page('/friends')[1])
        body = self.page('/friends')[1]
        self.assertNotIn(self.code, body)       # never the owner's own trust code
        self.assertIn('10.0.0.42', body)
        self.assertNotIn('http-equiv', body)    # the page is never loaded again by itself
        room = self.request('GET', '/v1/room', self.unlock())[1]
        self.assertEqual((room['code'], room['screen'], room['code_failed']), ('ABCD-EFGH', True, False))

    def live(self, path='', method='GET', headers=None):
        status, body = self.page('/friends-live' + path, method, headers)
        self.assertEqual(status, 200, body)
        return body.split('\x1e')

    def test_the_open_page_learns_what_changed(self):
        self.until(lambda: 'ABCD-EFGH' in self.live()[1])
        before = self.live()
        self.assertEqual(before[2], '0')
        self.assertEqual(self.live(), before)
        ticket = self.ticket()
        people, invite, asking = self.live()
        self.assertEqual((asking, invite), ('1', before[1]))
        self.assertIn('Batata', people)
        number = self.me(ticket)[1]['id']
        self.assertEqual(self.page(f'/friends-live/{number}/allow', 'POST', {'Origin': 'http://evil.example'})[0], 403)
        self.assertEqual(self.live(f'/{number}/allow', 'POST')[2], '0')
        self.assertEqual(self.me(ticket)[1]['state'], 'in')
        script = self.page('/live.js')
        self.assertIn('innerHTML', script[1])
        self.assertIn('/live.js', self.page('/')[1])

    def test_an_owners_device_comes_in_by_itself(self):
        time.sleep(.55)
        status, data = self.request('POST', '/v1/room/ask', {'X-Upvo-Name': 'Stoks', **self.unlock()})
        self.assertEqual(status, 200)
        self.assertEqual(self.me(data['ticket'])[1]['state'], 'in')

    # The screen

    KEY, OTHER, HEADER = b'\0\0\0\1\x65' + b'k' * 3000, b'\0\0\0\1\x41' + b'p' * 400, b'\0\0\0\1\x67set\0\0\0\1\x68set'

    def screen(self, others=8):
        def record(kind, data):
            return kind + struct.pack('>I', len(data)) + data
        out = record(b'I', struct.pack('>IB', 48000, 2)) + record(b'H', self.HEADER) + record(b'V', self.KEY) + record(b'A', b'sound')
        for _ in range(others):
            out += record(b'V', self.OTHER) + record(b'A', b'sound')
        (Path(self.temp.name) / 'screen').write_bytes(out)

    def watch(self, ticket):
        made = Friend.__new__(Friend)
        made.socket = socket.create_connection(('127.0.0.1', PORT), timeout=8)
        self.addCleanup(made.socket.close)
        made.socket.sendall(f'POST /v1/room/watch HTTP/1.1\r\nHost: x\r\nX-Orbit-Play-Client: 1\r\nAuthorization: Bearer {ticket}\r\n\r\n'.encode())
        head = b''
        while not head.endswith(b'\r\n\r\n') and (got := made.socket.recv(1)):
            head += got
            if b'}' in head:
                break
        made.head = head.decode()
        return made

    def piece(self, viewer):
        def whole(size):
            data = b''
            while len(data) < size:
                got = viewer.socket.recv(size - len(data))
                if not got:
                    return None
                data += got
            return data
        head = whole(5)
        if head is None:
            return None, b''
        return head[:1], whole(struct.unpack('>I', head[1:])[0])

    def picture(self, viewer):
        """What a viewer gets up to its first picture."""
        got = []
        while not got or got[-1][0] not in (b'V', None):
            got.append(self.piece(viewer))
        return got

    def test_everyone_sees_the_screen(self):
        self.screen()
        tickets = [self.inside(name)[0] for name in ('A', 'B', 'C')]
        viewers = []
        for ticket in tickets:
            viewer = self.watch(ticket)
            self.assertIn('101', viewer.head)
            viewers.append(viewer)
        for viewer in viewers:
            got = self.picture(viewer)
            kinds = [kind for kind, _ in got]
            self.assertLess(kinds.index(b'H'), kinds.index(b'V'))
            self.assertEqual(got[-1][1], b'\1' + self.KEY)      # always starts with a whole picture
            self.assertIn((b'S', bytes([2, 0])), got + [self.piece(viewer) for _ in range(3)])
        room = self.request('GET', '/v1/room', self.unlock())[1]
        self.assertEqual((room['viewers'], room['picture']), (3, 2))
        self.assertTrue(all(p['watching'] for p in room['people']))
        # Remote Play is the helper's own now, and its ports stay closed to friends.
        self.assertEqual(self.request('GET', '/v1/session', self.unlock())[1]['code'], 'shared')
        self.assertEqual((Path(self.temp.name) / 'link-remote-play').read_text(), '0')
        for viewer in viewers:
            viewer.socket.close()
        owner = self.unlock()
        self.until(lambda: self.request('GET', '/v1/session', owner)[0] == 200, 6)

    def test_a_better_picture_is_the_owners_choice(self):
        """High and Best ask the PS5 for more, as HEVC; an older app brings H.264 back for everyone,
        and Automatic is what it always was."""
        def record(kind, data):
            return kind + struct.pack('>I', len(data)) + data
        root = Path(self.temp.name)
        (root / 'screen').write_bytes(record(b'H', b'\0\0\0\1\x67set') + b''.join(
            record(b'V', b'\0\0\0\1' + (b'\x65' if n % 30 == 0 else b'\x41') + bytes(300)) for n in range(60)))
        (root / 'screen-hevc').write_bytes(record(b'H', b'\0\0\0\1\x40\1vps\0\0\1\x42\1sps') + b''.join(
            record(b'V', b'\0\0\0\1' + (b'\x26\1' if n % 30 == 0 else b'\x02\1') + bytes(300)) for n in range(60)))
        asked = lambda: (root / 'asked').read_text().split('\n')[:-1] if (root / 'asked').exists() else []
        token = self.unlock()
        room = lambda: self.request('GET', '/v1/room', token)[1]
        order = lambda what: self.request('POST', '/v1/room/' + what, token)[0]

        def watch(ticket, extra=''):
            made = socket.create_connection(('127.0.0.1', PORT), timeout=5)
            self.addCleanup(made.close)
            made.sendall(f'POST /v1/room/watch HTTP/1.1\r\nHost: x\r\nX-Orbit-Play-Client: 1\r\n{extra}Authorization: Bearer {ticket}\r\n\r\n'.encode())
            stream = made.makefile('rb')
            while stream.readline() not in (b'\r\n', b''):
                pass
            return stream

        def whole(stream):
            """The first whole picture there is."""
            for _ in range(400):
                head = stream.read(5)
                data = stream.read(struct.unpack('>I', head[1:])[0])
                if head[:1] == b'V' and data[0]:
                    return data[5]
            self.fail('no whole picture')
        hevc = 'X-Upvo-Video: hevc\r\n'
        ana, _ = self.inside('Ana')
        first = watch(ana, hevc)
        self.assertEqual(whole(first), 0x65)
        self.assertEqual((asked()[0], room()['quality'], room()['kbps'], room()['hevc']), ('3000 720 h264', 0, 3000, False))
        self.assertEqual((order('quality-4'), order('quality-x')), (409, 409))
        self.assertEqual(order('quality-1'), 200)
        self.until(lambda: asked()[-1] == '6000 720 hevc', 8)
        self.until(lambda: whole(first) == 0x26, 5)
        self.assertEqual((room()['quality'], room()['height'], room()['hevc']), (1, 720, True))
        # Somebody with an app that can't show it.
        bia, _ = self.inside('Bia')
        second = watch(bia)
        self.assertEqual(whole(second), 0x65)
        self.assertEqual(asked()[-1], '6000 720 h264')
        self.until(lambda: whole(first) == 0x65, 5)
        self.assertEqual(self.page('/friends/quality-2', 'POST')[0], 200)
        self.until(lambda: asked()[-1] == '10000 1080 h264', 8)
        self.assertEqual((root / 'orbit-play/screen-quality' if (root / 'orbit-play/screen-quality').exists() else next(root.rglob('screen-quality'))).read_text(), '0 2 0\n')
        self.assertEqual(order('quality-3'), 200)               # the least: a smaller picture too
        self.until(lambda: asked()[-1] == '1300 540 h264', 8)
        self.assertEqual((room()['quality'], room()['height'], room()['kbps']), (3, 540, 1300))
        self.assertEqual(order('quality-0'), 200)
        self.until(lambda: asked()[-1] == '3000 720 h264', 8)

    def test_hevc_that_does_not_come_is_given_up(self):
        (Path(self.temp.name) / 'screen').write_bytes(b'H' + struct.pack('>I', 8) + b'\0\0\0\1\x67set' + b'V' + struct.pack('>I', 105) + b'\0\0\0\1\x65' + bytes(100))
        token = self.unlock()
        ticket, _ = self.inside()
        self.assertEqual(self.request('POST', '/v1/room/quality-2', token)[0], 200)
        made = socket.create_connection(('127.0.0.1', PORT), timeout=5)
        self.addCleanup(made.close)
        made.sendall(f'POST /v1/room/watch HTTP/1.1\r\nHost: x\r\nX-Orbit-Play-Client: 1\r\nX-Upvo-Video: hevc\r\nAuthorization: Bearer {ticket}\r\n\r\n'.encode())
        asked = Path(self.temp.name) / 'asked'
        self.until(lambda: asked.exists() and asked.read_text().endswith('10000 1080 h264\n'), 10)
        self.until(lambda: self.request('GET', '/v1/room', token)[1]['picture'] == 2, 5)

    def test_the_owner_turns_the_screen_off(self):
        self.screen()
        ticket, _ = self.inside()
        viewer = self.watch(ticket)
        self.picture(viewer)
        self.live('/screen-0', 'POST')
        end = time.monotonic() + 5
        while self.piece(viewer)[0] is not None:
            self.assertLess(time.monotonic(), end)
        self.assertIn('409', self.watch(ticket).head)
        self.assertFalse(self.me(ticket)[1]['screen'])
        self.assertEqual(self.request('POST', '/v1/room/screen-1', self.unlock())[0], 200)
        self.assertIn('101', self.watch(ticket).head)

    def test_a_removed_friend_loses_the_screen(self):
        self.screen()
        (one, number), (two, _) = self.inside('A'), self.inside('B')
        gone, stays = self.watch(one), self.watch(two)
        self.picture(gone), self.picture(stays)
        self.page(f'/friends/{number}/remove', 'POST')
        end = time.monotonic() + 5
        while self.piece(gone)[0] is not None:
            self.assertLess(time.monotonic(), end)
        self.assertIsNotNone(self.piece(stays)[0])
        self.assertIn('404', self.watch(one).head)

    def test_a_slow_viewer_never_holds_the_others(self):
        self.screen(40)
        slow, fast = self.watch(self.inside('A')[0]), self.watch(self.inside('B')[0])
        pictures, end = 0, time.monotonic() + 3
        while time.monotonic() < end:
            pictures += self.piece(fast)[0] == b'V'
        self.assertGreater(pictures, 90)
        self.assertEqual(self.picture(slow)[-1][1][:1], b'\1')

    def test_the_screen_comes_back_and_its_viewers_stay(self):
        self.screen()
        self.paired_with(42)
        (Path(self.temp.name) / 'screen-profile').write_text('42 1234567890abcdef\n')
        (Path(self.temp.name) / 'switch-user').touch()          # another profile plays on the TV
        viewer = self.watch(self.inside()[0])
        self.picture(viewer)
        (Path(self.temp.name) / 'screen-cut').touch()           # the PS5 ends the stream
        got = [(b'', b'')]
        while (b'S', bytes([1, 0])) not in got:
            got.append(self.piece(viewer))
            self.assertIsNotNone(got[-1][0])
        after = self.picture(viewer)
        self.assertIn((b'S', bytes([2, 0])), after)
        self.assertIn((b'H', self.HEADER), after)               # a decoder starts anew
        self.assertEqual(after[-1][1], b'\1' + self.KEY)

    def test_a_silent_connection_holds_nobody(self):
        silent = [socket.create_connection(('127.0.0.1', PORT)) for _ in range(5)]
        start = time.monotonic()
        self.assertEqual(self.request('GET', '/v1/health')[0], 200)
        self.assertLess(time.monotonic() - start, 1)
        for made in silent:
            made.close()

    def remote(self):
        path = Path(self.temp.name) / 'pad-remote'
        return path.read_text().split() if path.exists() else None

    def relaunch(self, **extra):
        self.process.terminate()
        self.restart_with(extra)

    def restart_with(self, extra):
        self.process.wait(timeout=5)
        self.process.stdout.close()
        self.launch(**extra)

    def test_the_first_plays_with_the_controller_the_screen_brings(self):
        self.screen()
        self.paired_with(43)
        (Path(self.temp.name) / 'screen-profile').write_text('43 1234567890abcdef\n')
        self.relaunch(SF_TEST_WARM='1')
        friends = [Friend(self.inside(name)[0]) for name in ('A', 'B', 'C')]
        for friend in friends:
            self.until(lambda: (friend.told() or (0, 0))[1] == 1)
        friends[0].send(CROSS)
        self.until(lambda: (self.remote() or [''])[0] == '4000')
        # Three friends, and only two of the PS5's places beside the screen's own.
        self.assertEqual([self.pad(slot) is not None for slot in range(3)], [True, True, False])
        friends[1].send(CIRCLE)
        self.until(lambda: self.pad(0)[1] == '2000')
        self.assertEqual(self.remote()[0], '4000')
        # Without a screen any more, a controller of the other kind takes over.
        (Path(self.temp.name) / 'screen').unlink()
        (Path(self.temp.name) / 'screen-cut').touch()
        self.until(lambda: self.pad(2) and self.pad(2)[1] == '4000', 15)

    def test_no_controller_is_left_with_nobody(self):
        self.screen()
        tickets = [self.inside(name)[0] for name in ('A', 'B')]
        friends = [Friend(ticket) for ticket in tickets]
        for slot in range(2):
            self.until(lambda: self.pad(slot) and self.pad(slot)[0] == '1')
        self.picture(self.watch(tickets[1]))                    # the screen opens only now
        self.until(lambda: self.pad(0)[0] == '0')               # the first leaves the one they had
        friends[0].send(CROSS)
        self.until(lambda: (self.remote() or [''])[0] == '4000')
        self.assertEqual(self.pad(1)[0], '1')
        self.assertEqual(friends[0].told()[1], 1)

    def test_the_record_is_on_the_tv_for_a_photo(self):
        viewer, got = self.watch(self.inside('Marcelo')[0]), [(b'', b'')]
        while got[-1][0] is not None:                           # no screen here
            got.append(self.piece(viewer))
        self.until(lambda: 'reason 5' in self.live()[1])
        status, body = self.page('/log')
        self.assertEqual(status, 200)
        self.assertIn('screen: signs in as profile 2 (in front, logged in), Remote Play permission on', body)
        self.assertLessEqual(body.split('<pre>')[1].split('</pre>')[0].count('\n'), 20)
        self.assertNotIn(self.code, body.split('<pre>')[1])
        self.assertNotIn('Marcelo', body)
        self.assertEqual(self.page('/log', headers={'Host': 'evil'})[0], 403)

    def test_the_screen_stays_open_while_friends_are_here(self):
        """Closing the picture and opening it again takes no time, and it ends once they all left."""
        self.screen()
        self.paired_with(43)
        (Path(self.temp.name) / 'screen-profile').write_text('43 1234567890abcdef\n')
        self.relaunch(SF_TEST_WARM='1')
        ticket = self.inside()[0]
        friend = Friend(ticket)
        def record():
            return (Path(self.temp.name) / 'helper.log').read_text()
        viewer = self.watch(ticket)
        self.picture(viewer)
        self.until(lambda: 'first picture, milliseconds after it was wanted' in record())
        viewer.socket.close()
        time.sleep(3)                       # three times the wait that closes it here
        self.assertNotIn('screen: ended', record())
        self.picture(self.watch(ticket))
        friend.socket.close()
        self.request('POST', '/v1/room/leave', {'Authorization': 'Bearer ' + ticket})
        self.until(lambda: 'screen: ended' in record())

    def test_a_late_viewer_gets_a_whole_picture(self):
        """The PS5 sends a whole one at the start and when asked: somebody who comes later asks. If it
        doesn't answer, the stream begins again rather than leave them waiting for ever."""
        for how in ('ask', 'deaf'):
            with self.subTest(how):
                self.screen()
                self.relaunch(SF_TEST_SCREEN_ONCE=how)
                first = self.watch(self.inside('A')[0])
                self.picture(first)
                got = [self.piece(first)]
                end = time.monotonic() + 5
                while time.monotonic() < end:
                    got.append(self.piece(first))
                late = self.watch(self.inside('B')[0])
                late.socket.settimeout(12)
                seen = self.picture(late)
                self.assertEqual(seen[-1], (b'V', b'\1' + self.KEY))
                self.assertEqual((b'S', bytes([1, 0])) in seen, how == 'deaf')

    def test_a_second_profile_prepares_itself(self):
        self.screen()
        self.relaunch(SF_TEST_PREPARE='1')
        keys, front = Path(self.temp.name) / 'screen-key', Path(self.temp.name) / 'switch-user'
        self.live()                                             # somebody opened the friends page
        self.until(lambda: keys.exists() and '42-' in keys.read_text(), 10)
        front.touch()                                           # another profile, once
        self.until(lambda: '43-' in keys.read_text(), 10)
        front.unlink()                                          # and back to their own
        self.until(lambda: 'ready with the profile Second' in self.live()[1])
        viewer = self.watch(self.inside()[0])
        self.picture(viewer)
        self.assertIn('signs in as profile 2 (behind', (Path(self.temp.name) / 'helper.log').read_text())

    def test_the_page_sets_up_a_new_local_profile(self):
        self.screen()
        self.relaunch(SF_TEST_UNACTIVATED='1', SF_TEST_ACCOUNT_SETUP='1')
        self.assertIn('/friends/screen-here', self.live()[1])
        self.live('/screen-here', 'POST')
        self.assertIn('Restart the PS5', self.live()[1])
        self.assertIn('account setup for the screen: settings saved', (Path(self.temp.name) / 'helper.log').read_text())
        self.relaunch(SF_TEST_UNACTIVATED='1', SF_TEST_ACCOUNT_SETUP='1', SF_TEST_PREPARE='1')
        self.live()
        self.until(lambda: (Path(self.temp.name) / 'screen-key').exists(), 10)

    def paired_with(self, *profiles):
        """Pairings of the screen from an earlier day, as the helper keeps them."""
        (Path(self.temp.name) / 'screen-key').write_text(''.join(f'{p}-1234567890abcdef 0 0\n' for p in profiles))

    def test_the_screen_keeps_its_profile(self):
        self.screen()
        viewer = self.watch(self.inside()[0])
        self.picture(viewer)
        front = Path(self.temp.name) / 'switch-user'
        self.assertIn('second profile', self.live()[1])         # the TV's own profile is the screen's
        front.touch()                                           # somebody else logs in at the TV
        self.until(lambda: 'ready with the profile Local player' in self.live()[1])
        end = time.monotonic() + 2.5
        while time.monotonic() < end:
            self.assertNotIn(self.piece(viewer)[0], (None, b'S'))
        self.assertIn('/friends/screen-here', self.live()[1])
        self.live('/screen-here', 'POST')                       # and becomes the screen's, for real
        got = []
        while (b'S', bytes([2, 0])) not in got:
            got.append(self.piece(viewer))
            self.assertIsNotNone(got[-1][0])
        self.assertIn('43-', (Path(self.temp.name) / 'screen-key').read_text())
        front.unlink()                                          # the first profile plays on the TV again
        self.until(lambda: 'ready with the profile Second' in self.live()[1])

    def test_the_tv_keeps_its_controller(self):
        self.screen()
        self.paired_with(42, 43)
        (Path(self.temp.name) / 'screen-profile').write_text('42 1234567890abcdef\n')
        self.assertIn('ready with the profile Second', self.live()[1])     # 42 plays on the TV
        ticket, _ = self.inside()
        # A friend's own stream would sign in as the TV's profile: never.
        status, answer = self.request('POST', '/v1/session', {'Authorization': 'Bearer ' + ticket})
        self.assertEqual((status, answer['code']), (409, 'remote_play_disabled'))
        self.picture(self.watch(ticket))

    def test_taking_the_screens_profile_ends_it_once(self):
        self.screen()
        viewer = self.watch(self.inside()[0])
        self.picture(viewer)
        (Path(self.temp.name) / 'screen-cut').touch()
        got = [self.piece(viewer)]
        while got[-1][0] is not None:
            got.append(self.piece(viewer))
        self.assertNotIn((b'S', bytes([1, 0])), got)            # opening it again would turn the TV's controller off

    def test_a_screen_not_paired_yet_says_so(self):
        self.screen()
        (Path(self.temp.name) / 'screen-profile').write_text('43 1234567890abcdef\n')
        viewer, got = self.watch(self.inside()[0]), [(b'', b'')]
        while got[-1][0] is not None:
            got.append(self.piece(viewer))
        self.assertIn((b'S', bytes([3, 2])), got)

    def test_another_code_on_request_and_the_way_in(self):
        self.relaunch(SF_TEST_LINK_CODES='1', SF_TEST_LINK_WAY='"port_mapping":null,"server":{"public_endpoint":"203.0.113.7:9"},')
        self.until(lambda: 'ABCD-EFGH' in self.live()[1])
        self.assertIn('41701', self.live()[1])                  # the router opened nothing: say what to do
        self.live('/new-code', 'POST')
        self.until(lambda: 'WXYZ-2345' in self.live()[1])
        for mapped, words in (('100.70.1.2', 'CGNAT'), ('203.0.113.7', 'works from anywhere')):
            self.relaunch(SF_TEST_LINK_WAY='"port_mapping":"%s:41701 (UPnP)","server":{"public_endpoint":"203.0.113.7:41701"},' % mapped)
            self.until(lambda: words in self.live()[1])

    def restart(self):
        self.process.wait(timeout=5)
        self.process.stdout.close()
        self.launch()

    def test_a_crash_is_written_down_and_only_the_screen_stays_off(self):
        ticket, _ = self.inside()
        marker, log = Path(self.temp.name) / 'screen-starting', Path(self.temp.name) / 'helper.log'
        self.assertFalse(marker.exists())
        marker.touch()                                          # as while the screen starts
        self.process.send_signal(signal.SIGSEGV)
        self.restart()
        self.assertRegex(log.read_text(), r'crashed: signal 11, place -?\d+ from main')
        self.assertIn('screen left off', log.read_text())
        self.assertFalse(marker.exists())
        auth = self.unlock()
        room = self.request('GET', '/v1/room', auth)[1]
        self.assertFalse(room['screen'])
        self.assertEqual(self.request('POST', '/v1/room/screen-1', auth)[0], 200)   # the owner may try again
        friend = Friend(self.inside('Outro')[0])                # and controllers work meanwhile
        self.until(lambda: (friend.told() or (0, 0))[1] == 1)

    def test_the_screen_marker_goes_when_the_screen_ends(self):
        viewer, got = self.watch(self.inside()[0]), [(b'', b'')]
        while got[-1][0] is not None:
            got.append(self.piece(viewer))
        self.until(lambda: not (Path(self.temp.name) / 'screen-starting').exists())

    def test_why_there_is_no_picture(self):
        ticket, _ = self.inside()
        got = [self.piece(self.watch(ticket))]                  # no screen here: it can't connect
        viewer = self.watch(ticket)
        while got[-1][0] is not None:
            got.append(self.piece(viewer))
        self.assertIn((b'S', bytes([3, 5])), got)
        auth = self.unlock()
        proof = self.request('GET', '/v1/session', auth)[1]['proof']
        self.assertEqual(self.request('POST', '/v1/session', {**auth, 'X-Orbit-Play-Review': proof})[0], 200)
        viewer, got = self.watch(ticket), [(b'', b'')]
        while got[-1][0] is not None:
            got.append(self.piece(viewer))
        self.assertIn((b'S', bytes([3, 1])), got)               # the owner is using it directly


if __name__ == '__main__':
    unittest.main()
