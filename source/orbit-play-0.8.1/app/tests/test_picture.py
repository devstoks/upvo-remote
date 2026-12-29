"""The shared screen in datagrams: the real helper cuts the pictures, a bad network loses pieces."""
import os
import random
import select
import socket
import struct
import threading
import time
import unittest
import zlib

from orbit_play import picture, screen
from test_friends import HELPER, TEST_PORT, FriendsTests as Base


def record(kind, data):
    return kind + struct.pack('>I', len(data)) + data


def signed(start, size):
    body = start + os.urandom(size)
    return body + struct.pack('>I', zlib.crc32(body))


class BadNetwork:
    """The helper's port on another one, for both kinds of traffic, losing some datagrams."""

    def __init__(self, lost, seed=5):
        self.lost, self.random, self.stop, self.passed = lost, random.Random(seed), False, 0
        self.door = socket.create_server(('127.0.0.1', 0))
        self.port = self.door.getsockname()[1]
        self.here = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.here.bind(('127.0.0.1', self.port))
        self.there = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.there.connect(('127.0.0.1', TEST_PORT))
        for one in (self._connections, self._datagrams):
            threading.Thread(target=one, daemon=True).start()

    def _connections(self):
        inside, _ = self.door.accept()
        outside = socket.create_connection(('127.0.0.1', TEST_PORT))
        while not self.stop:
            for ready in select.select([inside, outside], [], [], .1)[0]:
                data = ready.recv(65536)
                if not data:
                    return
                (outside if ready is inside else inside).sendall(data)

    def _datagrams(self):
        client = None
        while not self.stop:
            for ready in select.select([self.here, self.there], [], [], .1)[0]:
                try:
                    if ready is self.here:
                        data, client = self.here.recvfrom(4096)
                        self.there.send(data)
                    else:
                        data = self.there.recv(4096)
                        if self.random.random() * 100 >= self.lost:
                            self.passed += 1
                            self.here.sendto(data, client)
                except OSError:
                    pass


@unittest.skipUnless(HELPER.is_file(), 'needs make test in ps5/')
class DatagramTests(unittest.TestCase):
    setUp, app, until, pad, owner, come_in = (getattr(Base, name) for name in ('setUp', 'app', 'until', 'pad', 'owner', 'come_in'))

    def pictures(self, lost, seconds=5):
        clip = [record(b'I', struct.pack('>IB', 48000, 2)), record(b'H', b'\0\0\0\1\x67set'), record(b'V', signed(b'\0\0\0\1\x65', 150000))]
        for number in range(600):
            clip += [record(b'V', signed(b'\0\0\0\1\x41', random.randrange(900, 9000))), record(b'A', struct.pack('>I', number) + b'sound')]
        (self.root / 'ps5/screen').write_bytes(b''.join(clip))
        self.come_in()
        network = BadNetwork(lost)
        self.addCleanup(setattr, network, 'stop', True)
        connection = screen.connect('127.0.0.1', network.port, self.batata.visit.guest_.ticket)
        self.addCleanup(connection.close)
        whole, sounds, end, worst, before = 0, [], time.monotonic() + seconds, 0, None
        got = []
        for kind, data in screen.packets(connection):
            if kind == b'V':
                now = time.monotonic()
                worst, before = max(worst, now - before) if before else 0, now
                content = data[1:].removeprefix(b'\0\0\0\1\x67set')
                self.assertEqual(zlib.crc32(content[:-4]), struct.unpack('>I', content[-4:])[0], 'a picture came out damaged')
                got.append(data[0])
            elif kind == b'A':
                sounds.append(struct.unpack('>I', data[:4])[0])
            if time.monotonic() > end:
                break
        self.assertEqual(got[0], 1)
        self.assertGreater(network.passed, 500, 'the pictures did not come in datagrams')
        return got, sounds, worst

    def test_every_picture_arrives_as_it_was_sent(self):
        got, sounds, worst = self.pictures(0)
        self.assertGreater(len(got), 200)
        self.assertEqual(sounds, list(range(sounds[0], sounds[0] + len(sounds))))

    def test_lost_pieces_are_worked_out_or_asked_for_again(self):
        got, sounds, worst = self.pictures(8)
        self.assertGreater(len(got), 200)
        self.assertLess(worst, .25)
        self.assertGreater(len(sounds), (sounds[-1] - sounds[0]) * .97)

    def test_without_datagrams_the_connection_carries_it(self):
        (self.root / 'ps5/screen').write_bytes(record(b'H', b'\0\0\0\1\x67set') + b''.join(
            record(b'V', b'\0\0\0\1' + (b'\x65' if n % 30 == 0 else b'\x41') + bytes(3000)) for n in range(120)))
        self.come_in()
        network = BadNetwork(100)
        self.addCleanup(setattr, network, 'stop', True)
        connection = screen.connect('127.0.0.1', network.port, self.batata.visit.guest_.ticket)
        self.addCleanup(connection.close)
        begun, count = time.monotonic(), 0
        for kind, data in screen.packets(connection):
            count += kind == b'V'
            if count > 100 or time.monotonic() - begun > 15:
                break
        self.assertGreater(count, 100)


class RestoreTests(unittest.TestCase):
    def test_strange_datagrams_are_ignored(self):
        parts, dice = picture.Assembler(), random.Random(1)
        for _ in range(5000):
            size = dice.randrange(60)
            data = bytearray(dice.randbytes(size))
            if data:
                data[0] = dice.choice(b'VA')
            parts.add(bytes(data), 1.0)
            parts.report(bytes(8), 1.0, 0.0)


if __name__ == '__main__':
    unittest.main()
