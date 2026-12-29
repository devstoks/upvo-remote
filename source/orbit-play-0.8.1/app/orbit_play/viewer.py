"""The widget that shows a friend's PS5 (screen.py) and takes the controls, in whichever window it is put."""
import socket
import sys
import threading
from types import SimpleNamespace

from PyQt6.QtCore import QObject, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QWidget

from . import screen as relay
from .awake import KeepAwake
from .display import ControllerPoller
from .friends import Channel, FriendSession
from .i18n import tr
from .inputs import PlayerInputs, PointerHider
from .settings import validate


LIGHT = 540       # lines of the light picture


class Screen(QWidget):
    """The latest picture, scaled to the widget, or words in its place."""

    def __init__(self, fit='fit'):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.frame, self.words, self.fit = None, '', fit

    def say(self, words):
        self.words = words
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('black'))
        if self.frame is not None:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            width, height = self.width(), self.height()
            across, down = width / self.frame.width(), height / self.frame.height()
            if self.fit != 'stretch':
                across = down = (max if self.fit == 'fill' else min)(across, down)
            size = self.frame.width() * across, self.frame.height() * down
            painter.drawImage(QRectF((width - size[0]) / 2, (height - size[1]) / 2, *size), self.frame)
        if self.words:
            painter.fillRect(self.rect(), QColor(0, 0, 0, 150 if self.frame is not None else 0))
            painter.setPen(QColor('#F8F5FF'))
            painter.drawText(self.rect().adjusted(24, 24, -24, -24), int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), self.words)


class Viewer(QObject):
    """One friend's PS5 on this computer: its picture and sound here, and this person's controls there.
    Made, started and closed on the window's thread."""
    connected, ended = pyqtSignal(), pyqtSignal(str)
    _shown, _again = pyqtSignal(), pyqtSignal(bool)

    def __init__(self, request, window, fullscreen=lambda: None, active=lambda: True):
        super().__init__()
        self.friend, self.preferences = request['friend'], validate(request.get('settings', {}))
        self.window, self.fullscreen = window, fullscreen
        self.screen, self.speaker = Screen(self.preferences['picture']), relay.Speaker()
        self.screen.words = self.opening = tr('Opening the screen…')
        self.speaker.muted = not self.preferences['sound']
        self.sharp = request.get('sharp') is True
        self.light = request.get('light') is True       # a smaller picture, half as often: for a slow computer
        self.skipped = False
        self.decoder = self.connection = None
        self.newest, self.told, self.count = None, False, 0      # the latest picture, whether the window knows of it, and how many came
        self.lock, self.stopping, self.closed = threading.Lock(), threading.Event(), False
        self._shown.connect(self._show)
        self._again.connect(lambda waiting: self.closed or self.screen.say(tr('The screen is coming back…') if waiting else ''))
        self.channel = Channel(self.friend['address'], self.friend['port'], self.friend['ticket'], lambda: self._end('ended')).start()
        session = FriendSession(SimpleNamespace(cp_session=relay.Silent(), is_active=True), self.channel)
        ControllerPoller.preferences = self.preferences
        self.poller = None
        try:
            self.poller = ControllerPoller(session)
            self.poller.start()
        except Exception:
            self.poller = None       # the keyboard still plays
        self.inputs = PlayerInputs(window, self.screen, session.keys, keymap=self.preferences['keys'], command=self.command,
                                   mouse_aim=self.preferences['mouse_aim'], sensitivity=self.preferences['mouse_sensitivity'],
                                   mouse_session=session.mouse, active=active)
        self.hider = PointerHider(window, self.screen, self.inputs.aim)
        self.awake = KeepAwake()
        self.awake.start()

    def start(self):
        threading.Thread(target=self._receive, daemon=True).start()

    # What the window's buttons do

    def command(self, action):
        if action == 'fullscreen':
            self.fullscreen()
        elif action == 'sound':
            self.set_sound(self.speaker.muted)
        elif action == 'picture':
            modes = ('fit', 'fill', 'stretch')
            self.screen.fit = modes[(modes.index(self.screen.fit) + 1) % 3]
            self.screen.update()

    def set_sound(self, on):
        self.speaker.muted = not on

    def set_controls(self, on):
        self.inputs.set_on(on)
        if self.poller is not None:
            self.poller.set_on(on)

    def set_sharp(self, on):
        self.sharp = on
        if self.decoder is not None:
            self.decoder.sharp = on

    def set_light(self, on):
        self.light = on

    def details(self):
        """The picture's size, its kind, and how many came so far."""
        frame = self.screen.frame
        return (frame.width(), frame.height(), self.decoder.codec if self.decoder else '', self.count) if frame is not None else None

    # The picture

    def _picture(self, frame):
        """On the receiving thread: a copy the window can draw, always the latest."""
        if self.light:
            self.skipped = not self.skipped
            if self.skipped:
                return
        height = min(LIGHT, frame.height) if self.light else frame.height
        rgb = frame.reformat(width=round(frame.width * height / frame.height / 2) * 2, height=height, format='bgra')
        plane = rgb.planes[0]
        content = bytes(plane)
        image = QImage(content, rgb.width, rgb.height, plane.line_size, QImage.Format.Format_RGB32)
        with self.lock:
            # The image draws from `content`, so the two are kept together.
            self.newest, told, self.told = (image, content), self.told, True
            self.count += 1
        if not told:
            self._shown.emit()

    def _show(self):
        if self.closed:
            return      # was on its way when the screen was put away
        with self.lock:
            (self.screen.frame, self.content), self.told = self.newest, False
        if self.screen.words == self.opening:
            self.screen.words = ''
        self.screen.update()

    def _receive(self):
        why = 'connection'
        try:
            self.connection = relay.connect(self.friend['address'], self.friend['port'], self.friend['ticket'])
            self.decoder, said = relay.Decoder(self._picture, self.speaker.add, self.speaker.start), False
            self.decoder.sharp = self.sharp
            for kind, data in relay.packets(self.connection):
                if self.stopping.is_set():
                    return
                if kind == b'S' and len(data) == 2:
                    if data[0] == relay.LIVE and not said:
                        said = True
                        self.connection.settimeout(40)
                        self.connected.emit()
                    elif data[0] == relay.FAILED:
                        why = relay.REASONS[data[1]] if data[1] < len(relay.REASONS) else why
                        break
                    elif said and data[0] == 0:
                        why = 'ended'
                    elif said:
                        self._again.emit(data[0] != relay.LIVE)     # the PS5 ended it; its helper is opening it again
                else:
                    self.decoder.feed(kind, data)
            else:
                why = 'ended' if said else why
        except relay.Gone as gone:
            why = str(gone)
        except OSError:
            pass
        except Exception as error:
            why = 'decoder'
            print('UPVO_SCREEN_ERROR:' + type(error).__name__, file=sys.stderr, flush=True)
        self._end(why)

    def _end(self, why):
        if not self.stopping.is_set():
            self.stopping.set()
            self.ended.emit(why)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stopping.set()
        self.awake.stop()
        self.inputs.close()
        self.hider.close()
        if self.poller is not None:
            self.poller.stop()
        self.channel.stop()
        if self.connection is not None:
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.speaker.close()
