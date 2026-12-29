"""The shared screen: the helper built for this computer passes on a real H.264 and Opus stream,
and this app's player decodes it. Needs PyAV, as in the app's packages."""
import fractions
import struct
import unittest

try:
    import av
except ImportError:
    av = None
from orbit_play import screen
from test_friends import HELPER, PS5, TEST_PORT, FriendsTests as Base


def clip():
    """Sixty pictures, the first one whole, and their sound, in the test helper's format."""
    def record(kind, data):
        return kind + struct.pack('>I', len(data)) + data
    video = av.CodecContext.create('libx264', 'w')
    video.width, video.height, video.pix_fmt, video.time_base = 640, 360, 'yuv420p', fractions.Fraction(1, 60)
    video.gop_size = 600
    video.options = {'preset': 'ultrafast', 'tune': 'zerolatency'}
    sound = av.CodecContext.create('libopus', 'w')
    sound.sample_rate, sound.layout, sound.format, sound.options = 48000, 'stereo', 's16', {'frame_duration': '10'}
    out, header = [], None
    for number in range(60):
        frame = av.VideoFrame(640, 360, 'yuv420p')
        for plane, value in zip(frame.planes, (81, 90, 240)):       # red
            plane.update(bytes([value]) * plane.buffer_size)
        frame.pts = number
        for packet in video.encode(frame):
            data = bytes(packet)
            if header is None:
                at = data.index(b'\0\0\1\x65')
                header, data = data[:at], data[at:]
            out.append(record(b'V', data))
        tone = av.AudioFrame(format='s16', layout='stereo', samples=480)
        tone.planes[0].update(struct.pack('<h', 4000) * 960)
        tone.sample_rate, tone.pts = 48000, number * 480
        out += [record(b'A', bytes(packet)) for packet in sound.encode(tone)]
    return record(b'I', struct.pack('>IB', 48000, 2)) + record(b'H', header) + b''.join(out)


@unittest.skipUnless(av and HELPER.is_file(), 'needs PyAV and make test in ps5/')
class ScreenTests(unittest.TestCase):
    setUp, app, until, pad, owner, come_in = (getattr(Base, name) for name in ('setUp', 'app', 'until', 'pad', 'owner', 'come_in'))

    def test_the_picture_and_the_sound_are_decoded(self):
        (self.root / 'ps5/screen').write_bytes(clip())
        self.come_in()
        pictures, sounds, ready = [], [], []
        connection = screen.connect('127.0.0.1', TEST_PORT, self.batata.visit.guest_.ticket)
        self.addCleanup(connection.close)
        decoder = screen.Decoder(pictures.append, sounds.append, lambda: ready.append(1))
        for kind, data in screen.packets(connection):
            decoder.feed(kind, data)
            if len(pictures) > 90 and len(sounds) > 60:
                break
        self.assertEqual((pictures[0].width, pictures[0].height, bool(ready)), (640, 360, True))
        rgb = pictures[-1].reformat(format='rgb24')
        red, green, blue = bytes(rgb.planes[0])[:3]
        self.assertGreater(red, 200)
        self.assertLess(max(green, blue), 60)
        self.assertGreater(sum(map(len, sounds)), 48000)

    def test_the_real_player_from_the_question_to_the_end(self):
        (self.root / 'ps5/screen').write_bytes(clip())
        self.come_in()
        self.assertIsNone(self.batata.visit.snapshot()['chosen'])
        self.batata.start('friend_picture', {})
        self.until(lambda: self.batata.visit.snapshot()['picture'] == 'open', 25)
        self.stoks.room.look()
        self.until(lambda: (self.stoks.room.look(), self.stoks.room.viewers)[1] == 1)
        # They play with the controller the screen brings to the PS5, or with one of their own.
        self.until(lambda: self.pad()[0] == '1' or (self.root / 'ps5/pad-remote').exists())
        # The owner sees it at the same time, beside the friend, on this same picture.
        self.assertTrue(self.stoks.room.together())
        self.stoks.saved['registration'] = {'host': PS5}
        self.stoks.play({})
        self.until(lambda: self.stoks.visit.snapshot()['picture'] == 'open', 25)
        self.assertTrue(self.stoks.visit.snapshot()['own'])
        self.until(lambda: (self.stoks.room.look(), self.stoks.room.viewers)[1] == 2)
        self.stoks.start('friend_picture_stop', {})
        self.until(lambda: self.stoks.visit.state['stage'] == 'out', 15)
        self.assertEqual(self.batata.visit.snapshot()['picture'], 'open')
        self.batata.start('friend_picture_stop', {})
        self.until(lambda: self.batata.visit.snapshot()['picture'] is None, 15)
        self.assertEqual((self.batata.visit.state['chosen'], self.batata.visit.state['error']), ('pad', False), self.batata.visit.state)
        self.until(lambda: self.batata.visit.snapshot()['pad'] == 'live')

    def test_the_owner_stops_showing_it(self):
        (self.root / 'ps5/screen').write_bytes(clip())
        self.come_in()
        self.batata.start('friend_picture', {})
        self.until(lambda: self.batata.visit.snapshot()['picture'] == 'open', 25)
        self.stoks.start('room_screen', {'on': False})
        self.until(lambda: self.batata.visit.snapshot()['picture'] is None, 15)
        self.assertIn('stopped', self.batata.visit.snapshot()['message'])
        self.batata.start('friend_picture', {})
        self.until(lambda: 'not showing' in self.batata.visit.snapshot()['message'], 15)
        self.until(lambda: self.batata.visit.snapshot()['pad'] == 'live')


if __name__ == '__main__':
    unittest.main()
