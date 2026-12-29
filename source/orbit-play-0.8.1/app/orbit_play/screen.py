"""The screen of a friend's PS5, as its helper passes it on to everyone there (ps5/payload/relay.c).

Shown inside Upvo remote's window (stage.py), or by the player process in a window of its own. The
picture (H.264, or HEVC where everyone here can show it) and the sound (Opus) arrive as the PS5 made
them and are decoded here with FFmpeg (PyAV); the controls go to this person's own controller there.
"""
from collections import deque
from fractions import Fraction
import socket
import struct
import sys
import queue
import threading
import time

LIVE, FAILED = 2, 3
# Why there is no picture (relay.h), as the app is told.
REASONS = ('ended', 'busy', 'setup', 'passcode', 'pairing', 'connection', 'ended')
OFF = 'off'
SOUND_MS = 160      # sound older than this is skipped, so it keeps up with the picture


class Gone(Exception):
    """The PS5 ended or refused this viewer, with a name from REASONS."""


def can_hevc():
    try:
        import av
    except ImportError:
        return False
    return 'hevc' in av.codecs_available


def connect(address, port, ticket, timeout=8):
    made = socket.create_connection((address, port), timeout=timeout)
    made.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    made.sendall((f'POST /v1/room/watch HTTP/1.1\r\nHost: {address}:{port}\r\nX-Orbit-Play-Client: 1\r\n'
                  f'X-Upvo-Picture: datagrams\r\n' + ('X-Upvo-Video: hevc\r\n' if can_hevc() else '') + f'Authorization: Bearer {ticket}\r\n\r\n').encode('ascii'))
    head = b''
    while not head.endswith(b'\r\n\r\n'):
        got = made.recv(1)
        if not got or len(head) > 2048:
            raise OSError('no answer')
        head += got
    status = head.split(b' ', 2)[1]
    if status != b'101':
        made.close()
        raise Gone(OFF if status == b'409' else 'ended')
    made.settimeout(40)     # the PS5 may pair with itself first, once
    return made


def packets(connection):
    """Each piece as (type, content), until the PS5 hangs up. The picture and the sound come in
    datagrams where those get through (picture.py), and otherwise over the connection."""
    from . import picture
    arrived, over = queue.Queue(), threading.Event()
    address = connection.getpeername()[:2]
    last = [0.0, False]         # the last picture in datagrams, and whether those are what is shown

    def reader():
        problem = None
        try:
            for kind, data in _connection_packets(connection):
                if kind == b'U' and len(data) == 8:
                    threading.Thread(target=picture.receive, args=(*address, data, datagram, over.is_set), daemon=True).start()
                else:
                    arrived.put((kind, data, False))
        except (OSError, ValueError) as error:
            problem = error
        arrived.put((None, problem, False))

    def datagram(kind, data):
        arrived.put((kind, data, True))

    threading.Thread(target=reader, daemon=True).start()
    try:
        while True:
            kind, data, direct = arrived.get()
            if kind is None:
                if data is not None:
                    raise data
                return
            if kind == b'S' and data[:1] == b'\1':
                last[1] = False
            elif kind in (b'V', b'A'):
                now = time.monotonic()
                if direct:
                    if not last[1] and (kind == b'A' or not data[0]):
                        continue            # begins with a whole picture
                    last[:] = now, True
                elif last[1]:
                    if kind == b'A' or not data[:1] == b'\1' or now - last[0] < .5:
                        continue
                    last[1] = False         # datagrams stopped coming, and the connection took over
            yield kind, data
    finally:
        over.set()


def _connection_packets(connection):
    stream = connection.makefile('rb', buffering=1 << 16)
    while True:
        head = stream.read(5)
        if len(head) < 5:
            return
        size = struct.unpack('>I', head[1:])[0]
        if size > 8 << 20:
            raise OSError('unexpected data')
        data = stream.read(size)
        if len(data) < size:
            return
        yield head[:1], data


def codec_of(data):
    """'h264' or 'hevc', from the parameter sets or whole picture that data begins with; '' for neither."""
    at = data[:64].find(b'\0\0\1')
    if at < 0 or at + 4 >= len(data):
        return ''
    first, second = data[at + 3], data[at + 4]
    if not first & 0x81 and second == 1 and (16 <= first >> 1 <= 21 or 32 <= first >> 1 <= 34):
        return 'hevc'
    return 'h264' if first & 31 in (5, 7) else ''


SETS = {'h264': b'\0\0\1\x67', 'hevc': b'\0\0\1\x40'}      # how the parameter sets begin


class Decoder:
    """Turns the pieces into pictures and sound, and gives them to `picture` and `sound`."""

    def __init__(self, picture, sound=None, sound_format=None):
        import av
        self.av, self.picture, self.sound, self.sound_format = av, picture, sound, sound_format
        self.video = self.audio = self.header = None
        self.codec, self.sharp, self.enhance = '', False, None

    def feed(self, kind, data):
        if kind == b'H':
            if self.header is not None and data != self.header:
                self.video = None       # another stream
            self.header = data
        elif kind == b'V' and data:
            if self.video is not None and data[0] and codec_of(data[1:]) not in ('', self.codec):
                self.video = None       # the PS5 changed to the other kind
            if self.video is None:
                if not data[0]:
                    return      # begins with a whole picture
                self.codec = codec_of(data[1:]) or codec_of(self.header or b'') or 'h264'
                self.video = self.av.CodecContext.create(self.codec, 'r')
                self.video.thread_type = 'SLICE'
                self.video.options = {'flags': 'low_delay'}
                if SETS[self.codec] not in data[:64]:
                    data = b'\1' + (self.header or b'') + data[1:]
            try:
                for frame in self.video.decode(self.av.Packet(data[1:])):
                    self.picture(self._better(frame) if self.sharp else frame)
            except self.av.FFmpegError:
                self.video = None   # from the next whole picture on
        elif kind == b'I' and len(data) == 5 and self.sound is not None:
            rate, channels = struct.unpack('>IB', data)
            if rate not in (8000, 12000, 16000, 24000, 48000) or channels not in (1, 2):
                return
            self.audio = self.av.CodecContext.create('libopus' if 'libopus' in self.av.codecs_available else 'opus', 'r')
            self.audio.sample_rate = rate
            self.audio.layout = 'stereo' if channels == 2 else 'mono'
            self.resample = self.av.AudioResampler('s16', 'stereo', 48000)
            self.sound_format()
        elif kind == b'A' and self.audio is not None:
            try:
                for frame in self.audio.decode(self.av.Packet(data)):
                    for part in self.resample.resample(frame):
                        self.sound(bytes(part.planes[0])[:part.samples * 4])
            except self.av.FFmpegError:
                pass

    def _better(self, frame):
        """The same picture with its edges brought out, on this computer only (FFmpeg's CAS)."""
        shape = frame.width, frame.height, frame.format.name
        try:
            if self.enhance is None or self.enhance[0] != shape:
                graph = self.av.filter.Graph()
                steps = [graph.add_buffer(width=frame.width, height=frame.height, format=frame.format, time_base=Fraction(1, 60)),
                         graph.add('cas', 'strength=0.6'), graph.add('buffersink')]
                graph.link_nodes(*steps).configure()
                self.enhance = shape, graph
            frame.pts = None
            self.enhance[1].push(frame)
            return self.enhance[1].pull()
        except (self.av.FFmpegError, ValueError):
            self.sharp = False      # without it, then
            return frame


class Speaker:
    """48 kHz stereo to the computer's sound output, with a small reserve."""

    def __init__(self):
        self.lock, self.parts, self.size = threading.Lock(), deque(), 0
        self.device, self.muted = None, False

    def start(self):
        if self.device is not None:
            return
        import miniaudio
        try:
            self.device = miniaudio.PlaybackDevice(output_format=miniaudio.SampleFormat.SIGNED16, nchannels=2, sample_rate=48000, buffersize_msec=30)
            source = self._source()
            next(source)
            self.device.start(source)
        except Exception:
            self.device = None      # a computer without sound still shows the picture

    def add(self, data):
        with self.lock:
            self.parts.append(data)
            self.size += len(data)
            while self.size > SOUND_MS * 192:
                self.size -= len(self.parts.popleft())

    def _source(self):
        wanted, left, primed = (yield b''), b'', False
        while True:
            need = wanted * 4
            with self.lock:
                if not primed and self.size >= 40 * 192:
                    primed = True
                while primed and len(left) < need and self.parts:
                    part = self.parts.popleft()
                    self.size -= len(part)
                    left += part
            out, left = left[:need], left[need:]
            if len(out) < need:
                primed = False      # ran dry: gather a little again
            out = bytes(need) if self.muted else out + bytes(need - len(out))
            wanted = yield out

    def close(self):
        if self.device is not None:
            self.device.close()
            self.device = None


class Silent:
    """Stands where the stream engine's session is, for what a relayed screen doesn't have."""

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return lambda *values, **named: Silent()


def watch(request):
    """The player in a window of its own: returns the process's exit code. Says CONNECTED, or UPVO_SCREEN and why not."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication, QMainWindow
    from .display import quit_on_terminate
    from .runtime import ROOT
    from .viewer import Viewer

    app = QApplication.instance() or QApplication(['Upvo remote'])
    window, code = QMainWindow(), [0]
    window.setWindowTitle('Upvo remote Player')
    window.setWindowIcon(QIcon(str(ROOT / 'assets/brand/icon.png')))
    window.setStyleSheet('QMainWindow { background: black; } QWidget { font-size: 17px; }')
    window.resize(1280, 720)

    def full():
        window.showNormal() if window.isFullScreen() else window.showFullScreen()
        viewer.hider.set_active(window.isFullScreen())
    viewer = Viewer(request, window, full)
    window.video = viewer.screen
    window.setCentralWidget(viewer.screen)

    def ended(why):
        print('UPVO_SCREEN:' + why, flush=True)
        code[0] = 2
        app.quit()
    viewer.connected.connect(lambda: print('ORBIT_PLAY_CONNECTED', flush=True))
    viewer.ended.connect(ended)
    window.showFullScreen() if viewer.preferences['fullscreen'] else window.show()
    viewer.hider.set_active(window.isFullScreen())
    viewer.screen.setFocus(Qt.FocusReason.OtherFocusReason)
    quit_on_terminate(app)
    app.setQuitOnLastWindowClosed(True)
    viewer.start()
    try:
        app.exec()
    finally:
        viewer.close()
    return code[0]
