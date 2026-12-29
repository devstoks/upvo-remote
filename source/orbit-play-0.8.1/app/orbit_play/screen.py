"""The screen of a friend's PS5, as its helper passes it on to everyone there (ps5/payload/relay.c).

Runs as the player process. The picture (H.264) and the sound (Opus) arrive as the PS5 made them
and are decoded here with FFmpeg (PyAV); the controls go to this person's own controller there.
"""
from collections import deque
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


def connect(address, port, ticket, timeout=8):
    made = socket.create_connection((address, port), timeout=timeout)
    made.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    made.sendall((f'POST /v1/room/watch HTTP/1.1\r\nHost: {address}:{port}\r\nX-Orbit-Play-Client: 1\r\n'
                  f'X-Upvo-Picture: datagrams\r\nAuthorization: Bearer {ticket}\r\n\r\n').encode('ascii'))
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


class Decoder:
    """Turns the pieces into pictures and sound, and gives them to `picture` and `sound`."""

    def __init__(self, picture, sound=None, sound_format=None):
        import av
        self.av, self.picture, self.sound, self.sound_format = av, picture, sound, sound_format
        self.video = self.audio = self.header = None

    def feed(self, kind, data):
        if kind == b'H':
            if self.header is not None and data != self.header:
                self.video = None       # another stream
            self.header = data
        elif kind == b'V' and data:
            if self.video is None:
                if not data[0]:
                    return      # begins with a whole picture
                self.video = self.av.CodecContext.create('h264', 'r')
                self.video.thread_type = 'SLICE'
                self.video.options = {'flags': 'low_delay'}
                if b'\0\0\1\x67' not in data[:64]:
                    data = b'\1' + (self.header or b'') + data[1:]
            try:
                for frame in self.video.decode(self.av.Packet(data[1:])):
                    self.picture(frame)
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
    """The player: returns the process's exit code. Says CONNECTED, or UPVO_SCREEN and why not."""
    from types import SimpleNamespace
    from PyQt6.QtCore import QObject, QRectF, Qt, pyqtSignal
    from PyQt6.QtGui import QColor, QIcon, QImage, QPainter
    from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget
    from .display import ControllerPoller, quit_on_terminate
    from .friends import Channel, FriendSession
    from .i18n import tr
    from .inputs import PlayerInputs, PointerHider
    from .runtime import ROOT
    from .settings import validate

    friend, preferences = request['friend'], validate(request.get('settings', {}))
    app = QApplication.instance() or QApplication(['Upvo remote'])

    class Bridge(QObject):
        shown, ended, again = pyqtSignal(), pyqtSignal(str), pyqtSignal(bool)

    class Screen(QWidget):
        def __init__(self):
            super().__init__()
            self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
            self.frame = self.words = None

        def paintEvent(self, event):
            painter = QPainter(self)
            painter.fillRect(self.rect(), QColor('black'))
            if self.frame is None:
                painter.setPen(QColor('#F8F5FF'))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.words or '')
                return
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            width, height = self.width(), self.height()
            across, down = width / self.frame.width(), height / self.frame.height()
            if preferences['picture'] != 'stretch':
                across = down = (max if preferences['picture'] == 'fill' else min)(across, down)
            size = self.frame.width() * across, self.frame.height() * down
            painter.drawImage(QRectF((width - size[0]) / 2, (height - size[1]) / 2, *size), self.frame)
            if self.words:
                painter.fillRect(self.rect(), QColor(0, 0, 0, 150))
                painter.setPen(QColor('#F8F5FF'))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.words)

    window, screen, bridge, speaker = QMainWindow(), Screen(), Bridge(), Speaker()
    opening = screen.words = tr('Opening the screen…')
    window.video = screen
    window.setCentralWidget(screen)
    window.setWindowTitle('Upvo remote Player')
    window.setWindowIcon(QIcon(str(ROOT / 'assets/brand/icon.png')))
    window.setStyleSheet('QMainWindow { background: black; } QWidget { font-size: 17px; }')
    window.resize(1280, 720)
    speaker.muted = not preferences['sound']
    newest = [None, False]      # the latest picture, and whether the window was told of it
    lock, stopping, code = threading.Lock(), threading.Event(), [0]

    def picture(frame):
        rgb = frame.reformat(format='bgra')
        plane = rgb.planes[0]
        image = QImage(bytes(plane), rgb.width, rgb.height, plane.line_size, QImage.Format.Format_RGB32)
        with lock:
            newest[0], told, newest[1] = image.copy(), newest[1], True
        if not told:
            bridge.shown.emit()

    def show():
        with lock:
            screen.frame, newest[1] = newest[0], False
        if screen.words == opening:
            screen.words = ''
        screen.update()

    def receive():
        why = 'connection'
        try:
            connection[0] = connect(friend['address'], friend['port'], friend['ticket'])
            decoder, said = Decoder(picture, speaker.add, speaker.start), False
            for kind, data in packets(connection[0]):
                if kind == b'S' and len(data) == 2:
                    if data[0] == LIVE and not said:
                        said = True
                        connection[0].settimeout(40)
                        print('ORBIT_PLAY_CONNECTED', flush=True)
                    elif data[0] == FAILED:
                        why = REASONS[data[1]] if data[1] < len(REASONS) else why
                        break
                    elif said and data[0] == 0:
                        why = 'ended'
                    elif said and data[0] == LIVE:
                        bridge.again.emit(False)
                    elif said:
                        bridge.again.emit(True)     # the PS5 ended it; its helper is opening it again
                else:
                    decoder.feed(kind, data)
            else:
                why = 'ended' if said else why
        except Gone as gone:
            why = str(gone)
        except OSError:
            pass
        except Exception as error:
            why = 'decoder'
            print('UPVO_SCREEN_ERROR:' + type(error).__name__, file=sys.stderr, flush=True)
        if not stopping.is_set():
            bridge.ended.emit(why)

    def again(waiting):
        screen.words = tr('The screen is coming back…') if waiting else ''
        screen.update()

    def ended(why):
        print('UPVO_SCREEN:' + why, flush=True)
        code[0] = 2
        app.quit()

    def command(action):
        if action == 'fullscreen':
            window.showNormal() if window.isFullScreen() else window.showFullScreen()
            hider.set_active(window.isFullScreen())
        elif action == 'sound':
            speaker.muted = not speaker.muted

    connection = [None]
    bridge.shown.connect(show)
    bridge.ended.connect(ended)
    bridge.again.connect(again)
    channel = Channel(friend['address'], friend['port'], friend['ticket'], lambda: bridge.ended.emit('ended')).start()
    session = FriendSession(SimpleNamespace(cp_session=Silent(), is_active=True), channel)
    ControllerPoller.preferences = preferences
    poller = None
    try:
        poller = ControllerPoller(session)
        poller.start()
    except Exception:
        poller = None       # the keyboard still plays
    inputs = PlayerInputs(window, screen, session.keys, keymap=preferences['keys'], command=command, mouse_aim=preferences['mouse_aim'],
                          sensitivity=preferences['mouse_sensitivity'], mouse_session=session.mouse)
    hider = PointerHider(window, screen, inputs.aim)
    window.showFullScreen() if preferences['fullscreen'] else window.show()
    hider.set_active(window.isFullScreen())
    screen.setFocus()
    quit_on_terminate(app)
    app.setQuitOnLastWindowClosed(True)
    threading.Thread(target=receive, daemon=True).start()
    try:
        app.exec()
    finally:
        stopping.set()
        inputs.close()
        hider.close()
        if poller is not None:
            poller.stop()
        channel.stop()
        if connection[0] is not None:
            try:
                connection[0].shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        speaker.close()
    return code[0]
