"""Where a game is played inside Upvo remote's window: the picture, and the hub with everything about it."""
from PyQt6.QtCore import QEvent, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QStackedLayout, QToolButton, QWidget

from .i18n import N_, tr
from .inputs import COMMANDS, InputState, bindings
from .service import OWN_QUALITIES
from .widgets import ASSETS, Segments, button, column, frame, icon, rename, row, text

# By the number the PS5's helper knows each by, and in the order they are shown, least first.
QUALITIES = {3: N_('Minimum'), 0: N_('Recommended'), 1: N_('High'), 2: N_('Excellent')}
QUALITY_WORDS = {
    3: N_('540p, about 2 Mbps of your upload for each friend. For slow connections.'),
    0: N_('What works on nearly any connection: 720p, about 4 Mbps of your upload for each friend.'),
    1: N_('A cleaner picture in fast scenes: about 7 Mbps of your upload for each friend.'),
    2: N_('1080p: about 11 Mbps of your upload for each friend. For good connections on both sides.')}
# The same for a stream of one's own (service.OWN_QUALITIES).
OWN = (('least', N_('Minimum'), N_('540p at 4 Mbps. For slow connections.')), ('usual', N_('Recommended'), N_('720p at 10 Mbps.')),
       ('high', N_('High'), N_('1080p at 20 Mbps, in HEVC.')), ('best', N_('Excellent'), N_('1080p at 50 Mbps, in HEVC. For a cable or good Wi-Fi at home.')))
# What each person sees on their own computer, whatever comes from the PS5.
LOOKS = (('light', N_('Light'), N_('540p at 30 fps on your screen. For a computer that stutters.')), ('same', N_('Same as the PS5'), N_('The picture as it comes.')),
         ('sharp', N_('Sharper'), N_('Brings out the edges, so it looks less soft on a large screen. Uses a little more of your computer.')))


class HubButton(QToolButton):
    """An icon over its name. Off shows the crossed icon and a dimmer button."""

    def __init__(self, name, off=''):
        super().__init__()
        self.setObjectName('hub')
        self.pictures = icon(name), icon(off or name)
        self.setIcon(self.pictures[0])
        self.setIconSize(QSize(24, 24))
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)     # the keyboard stays with the game
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(66)

    def minimumSizeHint(self):
        return QSize(54, 66)

    def sizeHint(self):
        hint = super().sizeHint()
        return QSize(max(82, hint.width()) if self.toolButtonStyle() != Qt.ToolButtonStyle.ToolButtonIconOnly else 58, 66)

    def show_(self, label, on=None, enabled=True):
        """on: None for a button that only does something."""
        self.setText(label)
        self.setToolTip(label)
        self.setAccessibleName(label)
        self.setIcon(self.pictures[on is False])
        self.setEnabled(enabled)
        rename(self, 'hub' if on is None else 'hubOn' if on else 'hubOff')


class Opener(QToolButton):
    """The small Upvo button over a full-screen game, as on the phone: the hub is behind it."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(46, 46)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr('Show the options'))
        self.setAccessibleName(tr('Show the options'))
        self.mark = QPixmap(str(ASSETS / 'brand/orbit-mark.png'))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        painter.setOpacity(1 if self.underMouse() or self.isDown() else .45)      # there, and out of the way
        painter.setPen(QPen(QColor(255, 255, 255, 64), 1))
        painter.setBrush(QColor(11, 6, 22, 179))
        painter.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        size = self.mark.size().scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatio)
        painter.drawPixmap(QRectF((46 - size.width()) / 2, (46 - size.height()) / 2, size.width(), size.height()), self.mark, QRectF(self.mark.rect()))


class Bar:
    """What a stream (display.py) tells about its sound, microphone and statistics."""

    class _Nothing:
        def __getattr__(self, name):
            return lambda *values: None
    mic = stats = _Nothing()

    def __init__(self):
        self.sound = True
        self.mic_on = False

    def set_sound(self, on):
        self.sound = on

    def set_mic(self, on):
        self.mic_on = on


class Stage(QWidget):
    """Holds the player that inner.py runs here. It lives as long as the window, whatever page is open."""

    def __init__(self, window):
        from .inner import Hands
        super().__init__(window)
        self.window_, self.hands, self.bar = window, Hands(), Bar()
        self.player = self.view = None
        self.ending = []
        self.open = False           # its page is what the window shows
        self.dark = False           # the picture is turned off here, and the game goes on
        self.layout_ = QStackedLayout(self)
        self.idle = QWidget()
        self.idle.setObjectName('clear')
        self.layout_.addWidget(self.idle)

    def playing(self):
        """Whether keys and clicks go to the game."""
        return self.open and self.window_.sheet is None

    # For inner.py, on this thread

    def adopt(self, view):
        self.view = view
        self.layout_.addWidget(view)
        self.settle()

    def show_viewer(self, request, connected, ended):
        from .viewer import Viewer
        player = Viewer(request, self.window_, self.toggle_fullscreen, self.playing)
        player.connected.connect(connected)
        player.ended.connect(ended)
        self.adopt(player.screen)
        self._take(player)
        player.start()
        return player

    def show_session(self, session, preferences, over):
        from .display import Display
        player = Display(session, preferences, stage=self)
        player.window.closeRequested.connect(over)
        player.frame_thread.finished.connect(over)
        self._take(player)
        return player

    def _take(self, player):
        self.player = player
        player.set_controls(self.window_.service.view['controls'])
        self.window_.playing_here(player)
        self.settle()

    def take_down(self, player):
        view = self.view
        if player is None or player is not self.player:
            return
        self.player = self.view = None
        if hasattr(player, 'screen'):
            player.close()
        else:
            if not getattr(player, '_closed', False):       # closed already where the console ended it
                player.window.close()
            player.close()
            # Its counter of pictures sleeps between counts: kept until it notices.
            counter = player.fps_thread
            counter._running = False
            if counter.isRunning():
                self.ending.append(player)
                counter.finished.connect(lambda: player in self.ending and self.ending.remove(player))
        if view is not None:
            view.hide()
            self.layout_.removeWidget(view)
            view.setParent(None)
            view.deleteLater()
        self.dark = False
        self.settle()

    def shut(self):
        """The app is closing: nothing on other threads waits for this window any more."""
        self.take_down(self.player)
        self.hands.closed.set()

    # What is seen

    def settle(self):
        shown = self.view if self.view is not None and not self.dark else self.idle
        self.layout_.setCurrentWidget(shown)
        if self.open and self.view is not None:
            (getattr(self.view, 'video', self.view) if shown is self.view else self).setFocus(Qt.FocusReason.OtherFocusReason)

    def darken(self, on):
        self.dark = on
        self.settle()

    def toggle_fullscreen(self):
        self.window_.toggle_fullscreen()

    # The same for both kinds of player

    def sound(self):
        return not self.player.speaker.muted if hasattr(self.player, 'speaker') else self.bar.sound

    def toggle_sound(self):
        self.player.command('sound')

    def words(self):
        """'720p · HEVC', for what is on the stage."""
        found = self.player.details() if hasattr(self.player, 'details') else None
        return f"{found[1]}p · {'HEVC' if found[2] == 'hevc' else 'H.264'}" if found else ''


class StagePage(QWidget):
    """The window's page while there is a game, yours or a friend's."""
    HIDE_MS = 6000      # an open hub over a full-screen game goes away by itself

    def __init__(self, window):
        super().__init__()
        self.setObjectName('clear')
        self.window_, self.service, self.stage = window, window.service, window.stage
        self.full, self.typing = False, None
        self.outer = column(self, 12)
        self.head = QWidget()
        self.head.setObjectName('clear')
        line = row(self.head, 12, (6, 0, 6, 0))
        self.title, self.detail, self.numbers = text('', 'title', False), text('', 'soft', False), text('', 'soft', False)
        line.addWidget(self.title)
        line.addWidget(self.detail, 1)
        line.addWidget(self.numbers)
        self.outer.addWidget(self.head)
        self.box = frame('stage')
        self.inside = column(self.box, 0, (10, 10, 10, 10))
        self.inside.addWidget(self.stage)
        self.stage.show()
        self.outer.addWidget(self.box, 1)

        # In place of a picture
        old = self.stage.idle.layout()
        if old is not None:
            QWidget().setLayout(old)
        place = column(self.stage.idle, 14, (28, 28, 28, 28))
        place.addStretch(1)
        self.say, self.more = text('', 'title'), text('', 'soft')
        for part in (self.say, self.more):
            part.setAlignment(Qt.AlignmentFlag.AlignCenter)
            place.addWidget(part)
        place.addSpacing(6)
        line = row(spacing=14)
        line.addStretch(1)
        self.see = button(tr('See the screen'), 'solid', self.turn_on)
        self.only = button(tr('Controller only'), '', lambda: window.act('friend_pad'))
        self.back = button(tr('Bring it back here'), 'solid', lambda: window.act('player_view', {'apart': False}))
        for made in (self.see, self.only, self.back):
            made.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            line.addWidget(made)
        line.addStretch(1)
        place.addLayout(line)
        place.addStretch(1)

        self.hub = frame('hubBar')
        line = row(self.hub, 4, (10, 8, 10, 8))
        self.screen, self.pad, self.sound = HubButton('screen', 'screen-off'), HubButton('controls', 'pad-off'), HubButton('sound', 'sound-off')
        self.quality, self.guide = HubButton('quality'), HubButton('guide')
        self.apart, self.wide, self.leave = HubButton('apart', 'back-in'), HubButton('full', 'full-off'), HubButton('leave')
        for group in (((self.screen, self.toggle_screen), (self.pad, self.toggle_pad), (self.sound, self.toggle_sound)),
                      ((self.quality, self.ask_quality), (self.guide, self.show_guide)),
                      ((self.apart, self.toggle_apart), (self.wide, window.toggle_fullscreen)),
                      ((self.leave, self.go),)):
            if line.count():
                gap = frame('gap')
                gap.setFixedSize(1, 34)
                line.addSpacing(6)
                line.addWidget(gap)
                line.addSpacing(6)
            for made, action in group:
                made.clicked.connect(lambda *_, action=action: action())
                line.addWidget(made)
        self.outer.addWidget(self.hub, 0, Qt.AlignmentFlag.AlignHCenter)
        self.opener = Opener(self)
        self.opener.hide()
        self.opener.clicked.connect(self.toggle_hub)
        self.hiding = QTimer(self)
        self.hiding.setSingleShot(True)
        self.hiding.setInterval(self.HIDE_MS)
        self.hiding.timeout.connect(self.tuck_away)

    # Which game this is

    @staticmethod
    def kind(state):
        """'friend' for a room, one's own included, 'mine' for this PS5's own stream, None without a game."""
        if state['friend']['stage'] == 'in':
            return 'friend'
        return 'mine' if state['busy'] and state['stage'] in ('connecting', 'playing', 'reconnecting') and state['friend']['stage'] == 'out' else None

    def shown(self, state):
        self.stage.open = True
        self.stage.settle()
        QApplication.instance().installEventFilter(self)

    def left(self):
        QApplication.instance().removeEventFilter(self)
        self.type_(False)
        self.stage.open = False
        if self.stage.player is not None:
            self.stage.player.inputs.reset()

    # The hub

    def turn_on(self):
        if self.kind(self.window_.state) == 'friend':
            self.window_.act('friend_picture')
        else:
            self.stage.darken(False)
            self.window_.refresh()

    def toggle_screen(self):
        state = self.window_.state
        if self.kind(state) == 'friend':
            self.window_.act('friend_picture_off' if state['friend']['picture'] else 'friend_picture')
        else:
            self.stage.darken(not self.stage.dark)
            self.window_.refresh()

    def toggle_pad(self):
        on = not self.window_.state['view']['controls']
        if self.stage.player is not None:
            self.stage.player.set_controls(on)
        self.window_.act('player_view', {'controls': on})

    def toggle_sound(self):
        if self.stage.player is not None:
            self.stage.toggle_sound()
            self.window_.refresh()

    def toggle_apart(self):
        self.window_.act('player_view', {'apart': not self.window_.state['view']['apart']})

    def show_guide(self):
        if self.stage.player is not None:
            self.stage.player.inputs.show_controls()
            return
        from .player_ui import ControlsGuide
        guide = ControlsGuide(self.window_, self.service.preferences['keys'], self.service.preferences['mouse_aim'])
        guide.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        guide.open()

    def go(self):
        self.window_.act('friend_leave' if self.kind(self.window_.state) == 'friend' else 'stop')

    def ask_quality(self):
        ask_quality(self.window_)

    # Full screen: the picture alone, with a small button that opens the hub over it

    def set_full(self, on):
        if on == self.full:
            return
        self.full = on
        self.head.setVisible(not on)
        self.inside.setContentsMargins(*((0,) * 4 if on else (10,) * 4))
        self.outer.setSpacing(0 if on else 12)
        rename(self.box, 'stageFull' if on else 'stage')
        if on:
            self.outer.removeWidget(self.hub)
            self.hub.hide()
            self.place_hub()
            self.opener.show()
            self.opener.raise_()
        else:
            self.hiding.stop()
            self.opener.hide()
            self.outer.addWidget(self.hub, 0, Qt.AlignmentFlag.AlignHCenter)
            self.hub.show()
        rename(self.hub, 'hubFloat' if on else 'hubBar')
        player = self.stage.player
        if player is not None:
            (getattr(player, 'hider', None) or player.pointer).set_active(on)

    def place_hub(self):
        size = self.hub.sizeHint()
        self.hub.setGeometry((self.width() - size.width()) // 2, 64, size.width(), size.height())
        self.opener.move((self.width() - self.opener.width()) // 2, 10)

    def toggle_hub(self):
        if self.hub.isVisible():
            self.hub.hide()
        else:
            self.come_up()

    def come_up(self):
        self.place_hub()
        self.hub.show()
        self.hub.raise_()
        self.hiding.start()

    def tuck_away(self):
        if self.full and not self.hub.geometry().contains(self.mapFromGlobal(QCursor.pos())):
            self.hub.hide()
        elif self.full:
            self.hiding.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Where the names don't fit, the icons alone, with the names as tips.
        style = Qt.ToolButtonStyle.ToolButtonIconOnly if self.width() < 900 else Qt.ToolButtonStyle.ToolButtonTextUnderIcon
        for made in self.hub.findChildren(HubButton):
            made.setToolButtonStyle(style)
        if self.full:
            self.place_hub()

    # The keyboard plays on the friend's PS5 without a picture too, while this page is in front.

    def type_(self, on):
        if on and self.typing is None:
            self.keys, _ = bindings(self.service.preferences['keys'])
            self.typing = InputState(self.service.visit.keys)
        elif not on and self.typing is not None:
            self.typing.reset()
            self.typing = None

    def eventFilter(self, target, event):
        kind = event.type()
        if self.full and kind == QEvent.Type.MouseButtonPress and self.hub.isVisible() and self.window_.sheet is None:
            at = self.mapFromGlobal(event.globalPosition().toPoint())
            if not self.hub.geometry().contains(at) and not self.opener.geometry().contains(at):
                self.hub.hide()     # a click elsewhere closes it, and is not a button in the game
                return True
        if self.typing is None:
            return False
        if kind in (QEvent.Type.ApplicationDeactivate, QEvent.Type.WindowDeactivate):
            self.typing.reset()
            return False
        if kind not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.ShortcutOverride) or not isinstance(target, QWidget) \
                or target.window() is not self.window() or self.window_.sheet is not None:
            return False
        action = self.keys.get(event.key())
        if action is None or action in COMMANDS or event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.AltModifier):
            return False
        event.accept()
        if kind != QEvent.Type.ShortcutOverride and not event.isAutoRepeat():
            source = event.nativeScanCode() or event.key()
            self.typing.press(source, action) if kind == QEvent.Type.KeyPress else self.typing.release(source)
        return True

    # Several times a second

    def render_(self, state, busy):
        kind, friend, view = self.kind(state), state['friend'], state['view']
        here = self.stage.player is not None
        picture = friend['picture'] if kind == 'friend' else 'open' if state['stage'] == 'playing' else 'opening'
        choosing = kind == 'friend' and friend['chosen'] is None and not picture
        away = bool(picture) and not view['inner']
        self.title.setText(tr('Playing together') if kind == 'friend' and friend['own'] else tr('A friend’s PS5') if kind == 'friend' else tr('My PS5'))
        words = pad_words(friend) if kind == 'friend' else ''
        message = friend['message'] if kind == 'friend' else state.get('message') if state['stage'] != 'playing' else ''
        self.detail.setText(message or words)
        rename(self.detail, 'error' if kind == 'friend' and friend['error'] and message else 'soft')
        self.numbers.setText(self.stage.words())

        if choosing:
            say = tr('You are in. How do you want to play?'), tr('Choose Controller only if you can already see the TV. You can change it later.')
        elif away:
            say = tr('The screen is open in another window'), tr('Your controller, keyboard and mouse work there.')
        elif picture and not here:
            say = tr('Opening the screen…'), tr('This takes a few seconds.')
        elif self.stage.dark or not picture:
            say = tr('The screen is off here'), tr('The game goes on, and your controller works. Turn it on whenever you want.') if view['controls'] else tr('Your controls are off too.')
        else:
            say = '', ''
        self.say.setText(say[0])
        self.more.setText(say[1])
        self.see.setVisible(choosing or bool(kind) and (self.stage.dark or not picture) and not away)
        self.see.setText(tr('See the screen') if choosing else tr('Turn the screen on'))
        self.only.setVisible(choosing)
        self.back.setVisible(away)

        self.screen.show_(tr('Screen on') if picture and not self.stage.dark else tr('Screen off'), bool(picture) and not self.stage.dark, not away and not (kind == 'mine' and not here))
        self.pad.show_(tr('Controls on') if view['controls'] else tr('Controls off'), view['controls'], not away)
        sound = here and self.stage.sound()
        self.sound.show_(tr('Sound on') if sound else tr('Sound off'), sound, here)
        self.quality.show_(tr('Quality'))
        self.guide.show_(tr('Controls guide'))
        self.apart.show_(tr('Separate window') if not view['apart'] else tr('Back to the app'), None if not view['apart'] else False, view['apart'] or bool(picture))
        self.wide.show_(tr('Full screen') if not self.full else tr('Leave full screen'), None if not self.full else False, here or self.full)
        self.leave.show_(tr('Leave'))
        rename(self.leave, 'hubLeave')
        if self.full:
            self.place_hub()
        elif not here:
            self.stage.settle() if self.stage.layout_.currentWidget() is not self.stage.idle else None
        keys = self.service.visit.keys
        self.type_(kind == 'friend' and picture is None and not choosing and keys is not None and view['controls'] and self.isVisible())
        if self.typing is not None and self.typing.session is not keys:
            self.type_(False)


def pad_words(friend):
    """How this person's controller is on the friend's PS5."""
    if not friend['connected']:
        return tr('Connecting your controller…')
    if friend['pad'] == 'failed':
        return tr('The PS5 did not accept your controller')
    if friend['pad'] != 'live':
        return tr('Connecting your controller…')
    if not friend['allowed']:
        return tr('Your friend paused your controls')
    return tr('Your controller works. Press PS and choose who you are.')


def ask_quality(window):
    """The picture's quality: the owner's choice for everybody, and what each person does on their own computer."""
    state, sheet = window.state, window.ask(tr('Picture quality'), 620)
    friend, room = state['friend'], state['room']
    add = sheet.content.addWidget
    owner = room.get('picture') if friend['stage'] == 'out' or friend['own'] else None
    direct = StagePage.kind(state) == 'mine'
    if direct:
        add(text(tr('For the picture that comes from your PS5'), 'heading'))
        own = Segments([(key, tr(name)) for key, name, _ in OWN], tr('Picture quality'))
        about = {key: words for key, _, words in OWN}
        now_is = next((key for key, value in OWN_QUALITIES.items() if all(state['settings'].get(k) == v for k, v in value.items())), None)
        own.choose(now_is)
        told = text(tr(about[now_is]) if now_is else tr('Your own numbers, from Settings → Picture.'), 'soft')

        def take():
            told.setText(tr(about[own.value()]))
            window.act('own_quality', {'quality': own.value()})
            sheet.place()
        own.group.buttonClicked.connect(lambda *_: take())
        add(own)
        add(told)
        add(text(tr('The screen goes away for a few seconds when it changes. If it stutters, choose a lower one.'), 'small'))
    elif owner:
        add(text(tr('For everyone who sees the screen of your PS5'), 'heading'))
        choice = Segments([(n, tr(name)) for n, name in QUALITIES.items()], tr('Picture quality'))
        choice.choose(owner['quality'])
        words = text(tr(QUALITY_WORDS[owner['quality']]), 'soft')

        def choose():
            words.setText(tr(QUALITY_WORDS[choice.value()]))
            window.act('room_quality', {'quality': choice.value()})
            sheet.place()
        choice.group.buttonClicked.connect(lambda *_: choose())
        add(choice)
        add(words)
        add(text(tr('If somebody’s connection can’t take it, it goes down by itself, so nobody plays worse. The screen blinks for a few seconds when it changes.'), 'small'))
        if owner['live']:
            add(text(tr('Now: {height}p at {mbps} Mbps', height=owner['height'], mbps=f"{owner['kbps'] / 1000:g}"), 'lilac'))
    else:
        add(text(tr('The owner of the PS5 chooses it for everyone, in Upvo remote → Friends on the PS5 or here on their computer.') if friend['stage'] == 'in'
                 else tr('Connect to your PS5 to choose it. An older helper has to be replaced first.'), 'soft'))
    if not direct:
        add(text(tr('Only on your screen'), 'heading'))
        look = Segments([(key, tr(name)) for key, name, _ in LOOKS], tr('Only on your screen'))
        words_ = {key: words for key, _, words in LOOKS}
        seen = 'light' if state['view']['light'] else 'sharp' if state['view']['sharp'] else 'same'
        look.choose(seen)
        note = text(tr(words_[seen]), 'soft')

        def see():
            chosen = {'light': look.value() == 'light', 'sharp': look.value() == 'sharp'}
            note.setText(tr(words_[look.value()]))
            if hasattr(window.stage.player, 'set_sharp'):
                window.stage.player.set_sharp(chosen['sharp'])
                window.stage.player.set_light(chosen['light'])
            window.act('player_view', chosen)
            sheet.place()
        look.group.buttonClicked.connect(lambda *_: see())
        add(look)
        add(note)
        add(text(tr('It changes nothing for the others. The internet used stays the same: the PS5 sends one picture for everybody.'), 'small'))
    line = row()
    line.addWidget(button(tr('Done'), 'solid', sheet.close))
    line.addStretch(1)
    sheet.content.addLayout(line)
    sheet.open()
