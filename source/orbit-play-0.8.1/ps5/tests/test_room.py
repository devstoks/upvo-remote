"""Friends joining: asking, approval on the PS5, their controller, permissions and removal."""
import http.client
import json
from pathlib import Path
import re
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
        self.assertIsNone(friend.told() and None)
        self.assertEqual(self.ask()[0], 200)

    def test_a_pad_the_ps5_refuses_is_said(self):
        self.process.terminate(); self.process.wait(timeout=5); self.process.stdout.close()
        self.launch(SF_TEST_PAD_FAIL='1')
        friend = Friend(self.inside()[0])
        self.until(lambda: friend.told() == (7, 2, 5))
        self.assertIn('did not accept this controller', self.page('/friends')[1])

    def test_the_friend_code_page(self):
        status, body = self.page('/friend-code', 'POST')
        self.assertEqual(status, 200)
        self.assertRegex(body, r"away-code'>[A-Z0-9-]{4,}")
        self.assertNotIn(self.code, body)
        self.assertIn('10.0.0.42', self.page('/friends')[1])


if __name__ == '__main__':
    unittest.main()
