"""Upvo remote's window: native Qt screens over the service. No page, browser or local server."""
import json
from pathlib import Path
import re
import sys
import threading
import time

from PyQt6.QtCore import QDateTime, QEvent, QLocale, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QApplication, QBoxLayout, QComboBox, QFileDialog, QGridLayout, QLabel, QStackedWidget, QStyledItemDelegate,
                             QWidget)

from . import controls, i18n
from .friends import ALLOW
from .helper import FlowError
from .i18n import N_, tr
from .inner import InnerPlayer
from .inputs import qt_keys
from .stage import QUALITIES, QUALITY_WORDS, Stage, StagePage, ask_quality, pad_words
from .runtime import ROOT
from .widgets import (STYLE, Backdrop, Field, Fold, Lamp, Level, NavButton, Scroll, Segments, Sheet, Stepper, Stick,
                      Switch, SwitchRow, button, column, empty, frame, go, icon, load_fonts, picture, rename, row, text)

STAGES = {
    'find': (N_('Connect your console'), N_('Enter your PS5’s local address, then find it. If the Upvo remote helper isn’t running yet, start it from here.')),
    'trust': (N_('Make this computer yours'), N_('Enter the six-digit code from the Upvo remote notification on your PS5. You do this once: the PS5 then remembers this computer.')),
    'pair': (N_('A local connection'), N_('Upvo remote will exchange the Remote Play PIN and account ID for you.')),
    'pairing': (N_('Pairing with your PS5'), N_('Keep this user logged in on your console. This usually takes a few seconds.')),
    'ready': (N_('Ready when you are'), N_('Your pairing is saved for this PS5 user. Use a controller or the player’s keyboard controls.')),
    'connecting': (N_('Opening your stream'), N_('Keep your PS5 on the home screen while the connection starts.')),
    'passcode': (N_('Enter your passcode'), N_('This PS5 profile asks for its login passcode before it streams.')),
    'playing': (N_('Enjoy your game'), N_('Click the player to use your keyboard. Arrow keys navigate, Enter confirms and Esc goes back. Press F1 in the player for all controls.')),
    'recovery': (N_('Recover account settings'), N_('Restore the saved account settings before trying setup again. Your account ID will stay the same.')),
    'setup': (N_('Enable Remote Play'), N_('Experimental: we’ll enable Remote Play for this profile using its existing local account ID.')),
    'activation': (N_('Set up Remote Play'), N_('Experimental: we’ll create a local account ID so this PS5 profile can use Remote Play.')),
    'setup_unavailable': (N_('Setup unavailable'), N_('This PS5 helper does not offer account setup. No setup changes were made.')),
    'reconnecting': (N_('Restoring your stream'), N_('Upvo remote checks the selected PS5 user before each retry. You can stop at any time.')),
}
STATUSES = {
    'find': N_('Connect your console'), 'trust': N_('Trust this computer'), 'pair': N_('Ready to pair'), 'pairing': N_('Pairing…'),
    'ready': N_('Ready'), 'connecting': N_('Connecting…'), 'passcode': N_('PS5 passcode needed'), 'playing': N_('Playing'),
    'reconnecting': N_('Reconnecting…'), 'setup': N_('Remote Play setup needed'), 'activation': N_('Profile setup needed'),
    'recovery': N_('Recovery review needed'), 'setup_unavailable': N_('Setup unavailable'),
}
STOP = {'playing': N_('Stop playing'), 'connecting': N_('Stop connecting'), 'passcode': N_('Stop connecting'),
        'pairing': N_('Stop pairing'), 'reconnecting': N_('Stop reconnecting')}
SETUP_ERRORS = ('activation_required', 'remote_play_disabled', 'recovery_required', 'setup_unavailable')
SCREENS = (('home', 'home', N_('Main menu')), ('stage', 'screen', N_('Screen')), ('friends', 'friends', N_('Friends')),
           ('console', 'console', N_('My PS5')), ('settings', 'settings', N_('Settings')))
# What is under Settings, side by side at the top of each.
TABS = (('playback', N_('Picture')), ('controls', N_('Controls')), ('settings', N_('App')))
UNDER_SETTINGS = [key for key, _ in TABS]
POLL_MS, PAD_MS = 350, 40
QUALITY = {'excellent': N_('Excellent connection'), 'good': N_('Good connection'), 'unstable': N_('Unstable connection: move closer to the router or use a cable')}


def LOCAL_HELP():
    return tr('Play on the same network without internet. The picture goes straight from the PS5 to this computer through your router, so what counts is its signal, not your internet speed.')


def local_words(local, stage):
    if not local['enabled']:
        return tr('Play on the same network, without internet')
    if local['quality']:
        return f"{tr(QUALITY[local['quality']])} · {local['ms']} ms"
    return tr('On. Nothing goes through the internet.')


def console_label(console):
    return console.get('name') or console.get('console_name') or 'PS5'


def label(value, name=''):
    """A single line that is cut with … rather than widening the window."""
    return Elided(value, name)


class Elided(QLabel):
    def __init__(self, value='', name=''):
        super().__init__()
        self.setObjectName(name)
        self.setMinimumWidth(20)
        self.full = ''
        self.say(value)

    def say(self, value):
        self.full = value
        self.setToolTip(value)
        self.fit()

    def fit(self):
        super().setText(QFontMetrics(self.font()).elidedText(self.full, Qt.TextElideMode.ElideRight, max(20, self.contentsRect().width())))

    def sizeHint(self):
        hint = super().sizeHint()
        return QSize(QFontMetrics(self.font()).horizontalAdvance(self.full) + 2, hint.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


def labelled(caption, *widgets):
    box = QWidget()
    box.setObjectName('clear')
    layout = column(box, 8)
    layout.addWidget(text(caption))
    for widget in widgets:
        layout.addWidget(widget)
    return box


def combo(name=''):
    made = QComboBox()
    made.setObjectName(name)
    # The styled delegate lets the sheet round and pad the list on every system.
    made.setItemDelegate(QStyledItemDelegate(made))
    made.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    made.setMinimumContentsLength(8)
    made.wheelEvent = lambda event: event.ignore()
    return made


class Page(QWidget):
    """One screen: its title on the landscape, and under it a panel for each thing that belongs together."""

    def __init__(self, window, title, intro=''):
        super().__init__()
        self.setObjectName('clear')
        self.window_, self.service = window, window.service
        self.outer = column(self, 16)
        self.title = text(title, 'title')
        self.intro = text(intro, 'soft')
        head = column(spacing=6, margins=(12, 0, 12, 0))
        head.addWidget(self.title)
        head.addWidget(self.intro)
        self.outer.addLayout(head)
        self.title.setVisible(bool(title))
        self.intro.setVisible(bool(intro))
        self.panel = self.group()

    def group(self, title=''):
        """A new panel at the end; what is added to self.body goes there."""
        panel = frame('panel')
        self.outer.addWidget(panel)
        self.body = column(panel, 16, (28, 24, 28, 26))
        if title:
            self.body.addWidget(text(title, 'heading'))
        return panel

    def shown(self, state):
        """The screen was opened."""

    def left(self):
        """Another screen was opened."""

    def render_(self, state, busy):
        """The service's state, several times a second."""


def person_words(person):
    if person['waiting']:
        return tr('wants to join your PS5')
    if not person['here']:
        return tr('Away for a moment')
    if person['pad'] == 'failed':
        return tr('The PS5 did not accept this controller')
    if not person['allowed']:
        return tr('Watching only')
    if person['pad'] == 'making':
        return tr('Connecting the controller…')
    return tr('Playing with the picture') if person['watching'] else tr('Playing')


def avatar(name, size=46):
    made = QLabel(name[:1].upper())
    made.setObjectName('avatar')
    made.setFixedSize(size, size)
    made.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return made


class People(QWidget):
    """Who is on your PS5 and who asks to join, with what each one may use."""

    def __init__(self, window, nobody):
        super().__init__()
        self.setObjectName('clear')
        self.window_, self.nobody, self.shown_ = window, nobody, None
        self.rows = column(self, 10)

    def render_(self, room):
        shown = (room['available'], room['people'])
        if shown == self.shown_:
            return
        self.shown_ = shown
        empty(self.rows)
        for person in room['people']:
            self.rows.addWidget(self.person(person))
        if not room['people']:
            self.rows.addWidget(text(tr('The helper on your PS5 is an older one, without friends.') if room['available'] is False
                                     else self.nobody if room['available'] else tr('Connect to your PS5 to see and let in your friends.'), 'soft'))
        if room['available'] is False:
            self.rows.addWidget(button(tr('Replace helper on PS5'), 'solid', lambda: self.window_.ask_replace({'host': self.window_.state.get('host')})),
                                0, Qt.AlignmentFlag.AlignLeft)

    def order(self, person, order):
        self.window_.act('room', {'id': person['id'], 'do': order})

    def person(self, person):
        name = person['name']
        cell = frame('cellOn' if person['waiting'] else 'cell')
        line = row(cell, 12, (12, 10, 12, 10))
        line.addWidget(avatar(name))
        words = column(spacing=0)
        words.addWidget(label(name, 'heading'))
        words.addWidget(label(person_words(person), 'small'))
        line.addLayout(words, 1)
        if person['waiting']:
            line.addWidget(button(tr('Allow'), 'solid', lambda: self.order(person, 'allow')))
            line.addWidget(button(tr('Refuse'), '', lambda: self.order(person, 'remove')))
            return cell
        for key, picture_name, on, off in (('pad', 'controls', tr('Take the controller from {name}', name=name), tr('Give {name} the controller', name=name)),
                                           ('keys', 'keyboard', tr('Take the keyboard from {name}', name=name), tr('Give {name} the keyboard', name=name)),
                                           ('mouse', 'mouse', tr('Take the mouse from {name}', name=name), tr('Give {name} the mouse', name=name))):
            held = bool(person['allowed'] & ALLOW[key])
            made = button('', 'may' if held else 'mayNot', lambda key=key: self.order(person, f"permit-{person['allowed'] ^ ALLOW[key]}"))
            made.setIcon(icon(picture_name))
            made.setIconSize(QSize(20, 20))
            made.setAccessibleName(on if held else off)
            made.setToolTip(on if held else off)
            line.addWidget(made)
        line.addWidget(button(tr('Remove'), 'link', lambda: self.order(person, 'remove')))
        return cell


class HomePage(QWidget):
    """What to do now, straight on the landscape; friends and the few things people change often are below."""

    def __init__(self, window):
        super().__init__()
        self.setObjectName('clear')
        self.window_ = window
        layout = column(self, 0, (6, 0, 6, 0))
        self.hello, self.headline, self.status = text('', 'heroSoft'), text('', 'hero'), text('', 'heroSoft')
        layout.addWidget(self.hello)
        layout.addSpacing(2)
        layout.addWidget(self.headline)
        layout.addSpacing(8)
        layout.addWidget(self.status)
        layout.addSpacing(26)
        line = row(spacing=14)
        self.play = button('', 'big', window.play)
        self.play.setIcon(icon('play'))
        self.play.setIconSize(QSize(24, 24))
        self.visit = button('', 'bigSoft', lambda: window.open('stage' if window.state['friend']['stage'] == 'in' else 'friends'))
        line.addWidget(self.play)
        line.addWidget(self.visit)
        line.addStretch(1)
        layout.addLayout(line)
        layout.addSpacing(40)

        cards = self.cards = row(spacing=18)
        friends = frame('card')
        inside = column(friends, 12, (24, 18, 20, 22))
        head = row(spacing=10)
        head.addWidget(label(tr('Friends on my PS5'), 'heading'), 1)
        self.invite = button(tr('Invite'), 'link', window.ask_invite)
        head.addWidget(self.invite)
        inside.addLayout(head)
        self.people = People(window, tr('Nobody yet. Choose Invite and send a friend what they need to join.'))
        inside.addWidget(self.people)
        inside.addStretch(1)
        cards.addWidget(friends, 6)
        quick = frame('card')
        self.lines = column(quick, 0, (24, 8, 18, 8))
        self.local = Switch()
        self.local.setAccessibleName(tr('Local mode'))
        self.local.setToolTip(LOCAL_HELP())
        self.local.clicked.connect(lambda *_: window.act('local_mode', {'enabled': self.local.isChecked()}))
        self.local_state = self.line('wifi', tr('Local mode'), self.local)
        self.away = self.line('globe', tr('Play away from home'), go(tr('Play away from home'), lambda: window.open('console')))
        self.quality = self.line('quality', tr('Picture quality'), go(tr('Picture quality'), self.show_quality))
        self.lines.addStretch(1)
        cards.addWidget(quick, 5)
        layout.addLayout(cards)

    def line(self, picture_name, title, control):
        if self.lines.count():
            self.lines.addWidget(frame('rule'))
        line = row(spacing=16, margins=(0, 15, 0, 15))
        mark = QLabel()
        mark.setPixmap(icon(picture_name).pixmap(QSize(24, 24)))
        line.addWidget(mark)
        words = column(spacing=1)
        words.addWidget(label(title, 'heading'))
        detail = text('', 'small')
        words.addWidget(detail)
        line.addLayout(words, 1)
        line.addWidget(control)
        self.lines.addLayout(line)
        return detail

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow = self.width() < 800
        self.cards.setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)
        self.headline.setStyleSheet('font-size: 38px;' if narrow else '')

    def show_quality(self):
        if self.window_.state['room'].get('picture'):
            ask_quality(self.window_)
        else:
            self.window_.open('playback')

    def shown(self, state):
        self.play.setFocus()

    def left(self):
        pass

    def render_(self, state, busy):
        stage, away, saved = state['stage'], state.get('link') or {}, state.get('consoles') or []
        user, friend = state.get('user'), state['friend']
        hour = QDateTime.currentDateTime().time().hour()
        hello = tr('Good morning') if 5 <= hour < 12 else tr('Good afternoon') if 12 <= hour < 18 else tr('Good evening')
        self.hello.setText(f'{hello}, {user}' if user else hello)
        current = next((c for c in saved if c['host'] == state.get('host')), None) if user else None
        chosen = next((g for g in state.get('games') or [] if g['id'] == state.get('game')), None) if stage == 'ready' and state.get('game') else None
        visiting = friend['stage'] != 'out'
        self.headline.setText(tr('You are on a friend’s PS5') if friend['stage'] == 'in' and not friend['own'] else
                              tr('Waiting for your friend') if visiting and not friend['own'] else
                              tr('Your PS5 is ready') if stage == 'ready' else tr('Your PS5 is on the screen') if stage == 'playing' else
                              tr('Play your PS5 from here') if stage == 'find' else tr(STATUSES.get(stage, 'Connect your console')))
        parts = [console_label(current) if current else '', tr('Away from home') if away.get('route') == 'away' else tr('At home') if away.get('route') == 'home' or user else '',
                 tr('starts in {game}', game=chosen['name']) if chosen else '']
        self.status.setText(tr('Connect once and play from this computer, at home or away.') if stage == 'find' and not saved
                            else tr('Choose Start playing to connect to it.') if stage == 'find' else ' · '.join(part for part in parts if part))
        self.play.setText(tr(STOP.get(stage, N_('Stop'))) if state['cancellable'] else tr('Start playing') if stage == 'ready' or saved else tr('Connect my PS5'))
        self.play.setEnabled((not busy or state['cancellable']) and not visiting)
        self.visit.setText(tr('Join a friend’s PS5') if not visiting else tr('See'))
        self.people.render_(state['room'])
        self.invite.setVisible(state['room']['available'] is True)
        settings, shared = state['settings'], state['room'].get('picture')
        self.quality.setText(tr('Friends: {quality} · {height}p', quality=tr(QUALITIES[shared['quality']]), height=shared['height']) if shared else
                             f"{settings['resolution']}p · {settings['fps']} fps · {settings['bitrate'] / 1000:g} Mbps")
        local = state['local']
        if not (busy and self.window_.last_action == 'local_mode'):
            self.local.setChecked(local['enabled'])
        self.local.setEnabled(not busy)
        self.local_state.setText(local_words(local, stage))
        self.away.setText(tr('Turn off local mode to play away from home.') if local['enabled']
                          else tr('On. Away from home, choose Start playing as usual.') if away.get('configured')
                          else tr('off').capitalize() if user else tr('Connect your PS5 to set up Remote Play.'))


class FriendsPage(Page):
    """Going to a friend's PS5, and the friends on yours. Playing there is on the Screen page."""

    def __init__(self, window):
        super().__init__(window, tr('Friends'), tr('Play on a friend’s PS5, or bring your friends to yours.'))
        # Joining
        self.join_box = QWidget()
        self.join_box.setObjectName('clear')
        join = column(self.join_box, 14)
        join.addWidget(text(tr('Join a friend’s PS5'), 'heading'))
        fields = row(spacing=16)
        self.name = Field(tr('For example, Ana'), 24)
        fields.addWidget(labelled(tr('Your name, as your friend will see it'), self.name, self.name.fault), 1)
        self.target = Field('ABCD-EFGH', 31)
        fields.addWidget(labelled(tr('Your friend’s code'), self.target, self.target.fault), 1)
        join.addLayout(fields)
        join.addWidget(text(tr('It is on their TV, in Upvo remote → Friends, and works from any internet connection. Without internet, on the same network, type the PS5’s address.'), 'small'))
        line = row(spacing=14)
        self.ask = button(tr('Ask to join'), 'solid', self.join)
        self.again = button(tr('Same friend as last time'), '', lambda: self.join(True))
        line.addWidget(self.ask)
        line.addWidget(self.again)
        line.addStretch(1)
        join.addLayout(line)
        for field in (self.name, self.target):
            field.returnPressed.connect(self.join)
        self.body.addWidget(self.join_box)
        # On the way
        self.on_box = QWidget()
        self.on_box.setObjectName('clear')
        inside = column(self.on_box, 4)
        self.on_title = text('', 'heading')
        self.on_detail = text('', 'soft')
        inside.addWidget(self.on_title)
        inside.addWidget(self.on_detail)
        self.body.addWidget(self.on_box)
        line = row(spacing=14)
        self.go_there = button(tr('Go to the screen'), 'solid', lambda: window.open('stage'))
        self.leave = button('', '', lambda: window.act('friend_leave'))
        line.addWidget(self.go_there)
        line.addWidget(self.leave)
        line.addStretch(1)
        self.body.addLayout(line)
        self.message = text('', 'soft')
        self.body.addWidget(self.message)
        self.firewall = button(tr('Allow in Windows Firewall'), 'solid', lambda: window.act('friend_firewall'))
        self.body.addWidget(self.firewall, 0, Qt.AlignmentFlag.AlignLeft)
        # Yours
        self.mine = self.group()
        head = row(spacing=10)
        head.addWidget(text(tr('Friends on my PS5'), 'heading'), 1)
        self.invite = button(tr('Invite'), '', window.ask_invite)
        head.addWidget(self.invite)
        self.body.addLayout(head)
        self.people = People(window, tr('Nobody yet. Choose Invite and send a friend what they need to join.'))
        self.body.addWidget(self.people)
        self.shared_box = QWidget()
        self.shared_box.setObjectName('clear')
        shared = column(self.shared_box, 0)
        shared.addWidget(frame('rule'))
        self.share = SwitchRow(tr('Show the screen to friends'), tr('Each friend chooses to see it or to use only the controller.'))
        self.share.box.clicked.connect(lambda *_: window.act('room_screen', {'on': self.share.box.isChecked()}))
        shared.addWidget(self.share)
        self.quality_box = QWidget()
        self.quality_box.setObjectName('clear')
        quality = column(self.quality_box, 10)
        quality.addWidget(frame('rule'))
        quality.addSpacing(6)
        quality.addWidget(text(tr('Picture quality for everyone')))
        self.quality = Segments([(n, tr(name)) for n, name in enumerate(QUALITIES)], tr('Picture quality'))
        self.quality.group.buttonClicked.connect(lambda *_: self.choose_quality())
        quality.addWidget(self.quality)
        self.quality_words = text('', 'small')
        quality.addWidget(self.quality_words)
        shared.addWidget(self.quality_box)
        self.body.addWidget(self.shared_box)

    def shown(self, state):
        friend = state['friend']
        if not self.name.text():
            self.name.setText(friend['name'])
        if not self.target.text():
            self.target.setText(friend['last'])
        if friend['stage'] == 'out':
            (self.target if self.name.text() else self.name).setFocus()

    def join(self, again=False):
        name = ' '.join(self.name.text().split())
        if not self.name.complain('' if name else tr('Type a name first, so your friend knows it is you.')):
            return
        if again is not True and not self.target.complain('' if self.target.text().strip() else tr('Type the code shown on your friend’s TV.')):
            return
        self.window_.act('friend_join', {'name': name, 'target': self.target.text(), 'again': again is True})

    def choose_quality(self):
        self.window_.act('room_quality', {'quality': self.quality.value()})
        self.quality_words.setText(tr(QUALITY_WORDS[self.quality.value()]))

    def render_(self, state, busy):
        friend = state['friend']
        stage, out = friend['stage'], friend['stage'] == 'out'
        self.join_box.setVisible(out)
        self.ask.setEnabled(not busy)
        self.again.setVisible(friend['again'])
        self.again.setEnabled(not busy)
        self.on_box.setVisible(not out)
        self.leave.setVisible(not out)
        self.leave.setText(tr('Leave') if stage == 'in' else tr('Cancel'))
        self.go_there.setVisible(stage == 'in')
        if stage == 'connecting':
            self.on_title.setText(tr('Looking for the PS5'))
            self.on_detail.setText(friend['message'])
        elif stage == 'waiting':
            self.on_title.setText(tr('Waiting for your friend’s answer'))
            self.on_detail.setText(tr('Their TV shows that {name} wants to join. They choose Allow in Upvo remote on the PS5.', name=friend['name']))
        elif stage == 'in':
            self.on_title.setText(tr('Playing together') if friend['own'] else tr('You are in'))
            self.on_detail.setText(pad_words(friend))
        self.message.setVisible(bool(friend['message']) and stage in ('out', 'in'))
        self.message.setText(friend['message'])
        rename(self.message, 'error' if friend['error'] else 'soft')
        self.firewall.setVisible(out and sys.platform == 'win32' and friend.get('blocked') is True)
        self.mine.setVisible(out or friend['own'])
        room = state['room']
        self.shared_box.setVisible(room['available'] is True)
        if room['screen'] != getattr(self, 'shared', None):
            self.shared = room['screen']
            self.share.box.setChecked(self.shared)
        picture_ = room.get('picture')
        self.quality_box.setVisible(bool(picture_) and room['screen'])
        if picture_ and picture_['quality'] != getattr(self, 'chosen', None):
            self.chosen = picture_['quality']
            self.quality.choose(self.chosen)
            self.quality_words.setText(tr(QUALITY_WORDS[self.chosen]))
        self.people.render_(room)
        self.invite.setVisible(room['available'] is True)


class ConsolePage(Page):
    def __init__(self, window):
        super().__init__(window, '')
        self.stage, self.shown_host, self.listed, self.games = None, None, None, None
        steps = row(spacing=8)
        self.steps = []
        for number, name in enumerate((tr('Find'), tr('Pair'), tr('Play')), 1):
            step = text(f'{number}   {name}', 'step', False)
            self.steps.append(step)
            steps.addWidget(step, 1)
        self.outer.insertLayout(0, steps)
        self.user = text('', 'lilac')
        self.body.addWidget(self.user)

        # Find
        self.find_box = QWidget()
        self.find_box.setObjectName('clear')
        find = column(self.find_box, 14)
        self.saved_box = QWidget()
        self.saved_box.setObjectName('clear')
        saved = column(self.saved_box, 8)
        saved.addWidget(text(tr('Saved consoles'), 'heading'))
        self.saved = column(spacing=8)
        saved.addLayout(self.saved)
        find.addWidget(self.saved_box)
        self.host = Field('192.168.0.42', 64)
        self.host.setAccessibleName(tr('Console address'))
        self.host.returnPressed.connect(self.find)
        self.find_button = button('', 'solid', self.find)
        find.addWidget(self.entry(tr('Console address'), self.host, self.find_button))
        launch = row(spacing=16)
        self.launch = button('', '', self.start_helper)
        launch.addWidget(self.launch)
        launch.addWidget(text(tr('No helper running yet? Upvo remote sends its helper through Payload Manager or your ELF loader and starts it.'), 'small'), 1)
        find.addLayout(launch)
        anywhere = Fold(tr('Not at home? Set up from anywhere'))
        anywhere.content.addWidget(text(tr('The PS5 must be on, online and running the Upvo remote helper. On the PS5, open the Upvo remote icon on its home screen, choose <strong>Play away from home</strong>, then <strong>Get a code</strong>. Enter that code and the trust code here.'), 'small'))
        codes = row(spacing=14)
        self.away_code, self.away_trust = Field('ABCD-EFGH', 31), Field('000000', 6)
        codes.addWidget(labelled(tr('Away code'), self.away_code, self.away_code.fault), 1)
        codes.addWidget(labelled(tr('Trust code'), self.away_trust, self.away_trust.fault), 1)
        anywhere.content.addLayout(codes)
        self.away_server = Field('https://link.example.com', 159)
        anywhere.content.addWidget(labelled(tr('Orbit Link server'), text(tr('Leave it empty for Upvo remote’s server.'), 'small'), self.away_server))
        self.join = button('', 'solid', self.join_link)
        anywhere.content.addWidget(self.join, 0, Qt.AlignmentFlag.AlignLeft)
        find.addWidget(anywhere)
        self.body.addWidget(self.find_box)

        # Trust code and login passcode
        self.code = Field('000000', 6, 'code')
        self.code.setAccessibleName(tr('Code shown on your PS5'))
        self.code.returnPressed.connect(self.trust)
        self.trust_button = button('', 'solid', self.trust)
        self.code_box = self.entry(tr('Code shown on your PS5'), self.code, self.trust_button,
                                   tr('This is Upvo remote’s device code. Your Remote Play PIN is handled automatically. No screen on the PS5? The code is also in <code>/data/orbit-play/trust-code.txt</code> on the PS5, for a file or FTP app.'))
        self.passcode = Field('0000', 4, 'code')
        self.passcode.setEchoMode(Field.EchoMode.Password)
        self.passcode.setAccessibleName(tr('PS5 login passcode'))
        self.passcode.returnPressed.connect(self.send_passcode)
        self.passcode_box = self.entry(tr('PS5 login passcode'), self.passcode, button(tr('Continue'), 'solid', self.send_passcode),
                                       tr('The four digits you enter when you log in to this profile on the PS5. Upvo remote keeps it only until you quit, to reconnect.'))
        self.game = combo()
        self.game.setAccessibleName(tr('Start in'))
        self.game.activated.connect(lambda *_: window.act('game', {'id': self.game.currentData() or ''}))
        self.game_box = labelled(tr('Start in'), self.game, text(tr('Upvo remote asks the PS5 to start the game as soon as your stream opens.'), 'small'))
        for box in (self.code_box, self.passcode_box, self.game_box):
            self.body.addWidget(box)

        self.actions = QWidget()
        self.actions.setObjectName('clear')
        line = row(self.actions, 14)
        self.primary, self.stop = button('', 'solid', self.go_on), button(tr('Stop'), '', lambda: window.act('stop'))
        self.change = button(tr('Change console'), 'link', lambda: window.act('change'))
        for made in (self.primary, self.stop, self.change):
            line.addWidget(made)
        line.addStretch(1)
        self.body.addWidget(self.actions)

        # Play away from home: Orbit Link, set up here at home once.
        self.away = Fold(tr('Play away from home'))
        self.away_status = text('', 'soft')
        self.away.content.addWidget(self.away_status)
        self.server_box = QWidget()
        self.server_box.setObjectName('clear')
        server = column(self.server_box, 10)
        server.addWidget(text(tr('Use your own Orbit Link server'), 'heading'))
        self.link_server, self.link_code = Field('https://link.example.com', 159), Field('ABCD-EFGH', 31)
        server.addWidget(labelled(tr('Server address'), self.link_server))
        server.addWidget(text(tr('Leave it empty to use Upvo remote’s server. It only introduces your devices; your stream goes straight between them.'), 'small'))
        server.addWidget(labelled(tr('Code from your server'), text(tr('Only if your server gives codes for new devices.'), 'small'), self.link_code))
        self.away.content.addWidget(self.server_box)
        self.away_on = button('', 'solid', lambda: window.act('link_setup', {'server': self.link_server.text().strip(), 'code': self.link_code.text().strip()}))
        self.away_off = button('', '', lambda: window.act('link_off'))
        line = row()
        line.addWidget(self.away_on)
        line.addWidget(self.away_off)
        line.addStretch(1)
        self.away.content.addLayout(line)
        self.body.addWidget(self.away)

        options = Fold(tr('Profile &amp; connection options').replace('&amp;', '&&'))
        self.profile = text('', 'soft')
        options.content.addWidget(self.profile)
        self.restore = button(tr('Restore account settings'), '', lambda: window.review('restore'))
        options.content.addWidget(self.restore, 0, Qt.AlignmentFlag.AlignLeft)
        ports = row(spacing=14)
        self.manager_port, self.loader_port = Field('8084', 5), Field('9021', 5)
        ports.addWidget(labelled(tr('Payload Manager port'), self.manager_port), 1)
        ports.addWidget(labelled(tr('ELF loader port'), self.loader_port), 1)
        options.content.addLayout(ports)
        options.content.addWidget(text(tr('Start helper on PS5 uses the ELF loader only when Payload Manager is unavailable.'), 'small'))
        self.autostart_text = tr('Payload Manager then starts Upvo remote’s helper each time the jailbreak loads it, so there is nothing to send after a PS5 restart. Upvo remote adds its helper to Payload Manager’s Autoload list and leaves the rest of that list alone.')
        self.autostart = SwitchRow(tr('Start the helper by itself on the PS5'), self.autostart_text)
        self.autostart.box.clicked.connect(self.set_autostart)
        options.content.addWidget(self.autostart)
        options.content.addWidget(text(tr('Use a trusted local network. Pairings are stored privately on this computer. The helper’s control channel uses local HTTP.'), 'small'))
        line = row(spacing=18)
        line.addWidget(button(tr('Export diagnostics'), 'link', window.save_diagnostics))
        self.forget = button(tr('Forget saved connections'), 'link', lambda: (window.act('forget'), options.open(False)))
        line.addWidget(self.forget)
        line.addStretch(1)
        options.content.addLayout(line)
        self.body.addWidget(options)

    def entry(self, caption, field, action, hint=''):
        line = row(spacing=10)
        line.addWidget(field, 1)
        line.addWidget(action)
        box = labelled(caption)
        box.layout().addLayout(line)
        box.layout().addWidget(field.fault)
        if hint:
            box.layout().addWidget(text(hint, 'small'))
        return box

    def shown(self, state):
        self.focus(state['stage'])

    def focus(self, stage):
        {'find': self.host, 'trust': self.code, 'passcode': self.passcode}.get(stage, self.primary).setFocus()

    def ports(self):
        return {'host': self.host.text().strip(), 'manager_port': self.manager_port.text().strip(), 'loader_port': self.loader_port.text().strip()}

    def find(self):
        host = self.host.text().strip()
        if self.host.complain('' if host else tr('Enter the console address shown on your PS5.')):
            self.window_.act('find', {'host': host})

    def start_helper(self):
        if not self.host.complain('' if self.host.text().strip() else tr('Enter your PS5’s local IP address, as shown in its network settings.')):
            return
        if self.replacing:
            self.window_.ask_replace(self.ports())
        else:
            self.window_.act('launch', self.ports())

    def join_link(self):
        code, trust = self.away_code.text().strip(), self.away_trust.text().strip()
        if not self.away_code.complain('' if re.fullmatch(r'[A-Za-z0-9-]{4,31}', code) else tr('Enter the away code shown on the PS5, such as ABCD-EFGH.')):
            return
        if not self.away_trust.complain('' if re.fullmatch(r'[0-9]{6}', trust) else tr('Enter the six-digit trust code shown on the PS5.')):
            return
        self.away_trust.clear()
        self.window_.act('link_join', {'code': code, 'trust': trust, 'server': self.away_server.text().strip()})

    def trust(self):
        if self.code.complain('' if re.fullmatch(r'[0-9]{6}', self.code.text()) else tr('Enter the six-digit code shown on your PS5.')):
            self.window_.act('trust', {'code': self.code.text()})

    def send_passcode(self):
        code = self.passcode.text()
        if self.passcode.complain('' if re.fullmatch(r'[0-9]{4}', code) else tr('Enter the four digits of this profile’s login passcode.')):
            self.passcode.clear()
            self.window_.act('passcode', {'code': code})

    def go_on(self):
        stage = self.window_.state['stage']
        if stage == 'recovery':
            self.window_.review('restore')
        elif stage in ('activation', 'setup'):
            self.window_.review('prepare')
        else:
            self.window_.act('play' if stage == 'ready' else 'pair')

    def set_autostart(self):
        state = self.window_.state
        host = self.host.text().strip() if state['stage'] == 'find' else state.get('host')
        wanted = self.autostart.box.isChecked()
        if not host:
            self.autostart.box.setChecked(False)
            self.window_.say(tr('Enter your PS5’s address first, then choose this again.'), True)
            return
        self.window_.act('autostart', {'host': host, 'enabled': wanted, 'manager_port': self.manager_port.text().strip()})

    def render_(self, state, busy):
        stage, last = state['stage'], self.window_.last_action
        title, intro = STAGES.get(stage, STAGES['find'])
        consoles, user = state.get('consoles') or [], state.get('user')
        self.title.setText(tr(title))
        self.title.show()
        self.intro.show()
        self.intro.setText(tr('Choose a saved console, or enter another PS5’s local address and find it. If the Upvo remote helper isn’t running yet, start it from here.')
                           if stage == 'find' and consoles else tr(intro))
        self.user.setVisible(bool(user))
        self.user.setText((tr('Playing as {user}', user=user) if stage == 'playing' else tr('PS5 profile: {user}', user=user)) if user else '')
        number = 1 if stage in ('find', 'trust') else 3 if stage in ('ready', 'connecting', 'passcode', 'playing') else 2
        for index, step in enumerate(self.steps, 1):
            rename(step, 'stepOn' if index == number else 'stepDone' if index < number else 'step')
        self.find_box.setVisible(stage == 'find')
        self.code_box.setVisible(stage == 'trust')
        self.passcode_box.setVisible(stage == 'passcode')
        self.actions.setVisible(stage not in ('find', 'trust'))
        if stage == 'passcode' and self.stage != 'passcode' and state.get('passcode_incorrect'):
            self.passcode.complain(tr('That passcode wasn’t accepted. Check it and try again.'))
        if state.get('host') != self.shown_host and not self.host.hasFocus() or self.shown_host is None:
            self.shown_host = state.get('host') or ''
            self.host.setText(self.shown_host)
        self.primary.setText(tr({'recovery': N_('Review restore'), 'setup': N_('Enable Remote Play'), 'activation': N_('Continue'),
                                 'ready': N_('Start playing'), 'connecting': N_('Start playing'),
                                 'playing': N_('Stream is open')}.get(stage, N_('Pair locally'))))
        self.primary.setVisible(stage not in ('setup_unavailable', 'passcode'))
        self.find_button.setText(tr('Finding…') if busy and stage == 'find' and last == 'find' else tr('Find console'))
        self.replacing = state.get('error') == 'version_mismatch' or (busy and last == 'replace')
        self.launch.setText((tr('Replacing…') if last == 'replace' else tr('Starting…')) if busy and last in ('launch', 'replace')
                            else tr('Replace helper on PS5') if self.replacing else tr('Start helper on PS5'))
        self.join.setText(tr('Connecting…') if busy and last == 'link_join' else tr('Connect through Orbit Link'))
        self.trust_button.setText(tr('Checking…') if busy and stage == 'trust' else tr('Trust this computer'))
        for field, key in ((self.manager_port, 'manager_port'), (self.loader_port, 'loader_port')):
            value = str(state['loader'][key])
            if not field.hasFocus() and field.property('shown') != value:
                field.setProperty('shown', value)
                field.setText(value)
        auto = state.get('autostart')
        if not (busy and last == 'autostart'):
            self.autostart.box.setChecked(auto in ('on', 'listed'))
        note = tr('Autoload is turned off in Payload Manager on this PS5: turn it on there.') if auto == 'listed' else tr('On for this PS5.') if auto == 'on' else ''
        self.autostart.detail.setText(f'{self.autostart_text} {note}'.strip())
        self.stop.setVisible(state['cancellable'])
        self.restore.setEnabled(not busy and state['can_restore'])
        self.profile.setText(tr('PS5 profile: {user}', user=user) if user else tr('Connect your PS5 to set up Remote Play.'))
        self.render_consoles(consoles, busy)
        self.render_games(state, stage)
        self.render_away(state.get('link') or {}, stage, user, busy)
        for widget in (self.find_button, self.launch, self.trust_button, self.primary, self.change, self.host, self.code, self.forget,
                       self.manager_port, self.loader_port, self.autostart.box, self.game, self.away_off, self.link_server, self.link_code,
                       self.away_code, self.away_trust, self.away_server, self.join):
            widget.setEnabled(not busy)
        if self.stage != stage:
            before, self.stage = self.stage, stage
            if before is not None and self.isVisible() and not busy:
                QTimer.singleShot(0, lambda: self.focus(stage))

    def render_consoles(self, consoles, busy):
        self.saved_box.setVisible(bool(consoles))
        if consoles != self.listed:
            self.listed = consoles
            empty(self.saved)
            for item in consoles:
                holder = QWidget()
                holder.setObjectName('clear')
                line = row(holder, 8)
                name, host = console_label(item), item['host']
                pick = button('', 'pickOn' if item['selected'] else 'pick', lambda host=host: (self.host.setText(host), self.window_.act('find', {'host': host})))
                pick.setAccessibleName(tr('Connect to {name} at {address}', name=name, address=host))
                words = column(pick, 1, (17, 9, 12, 9))
                detail = ' · '.join(part for part in (host, tr('paired') if item['paired'] else tr('not paired yet'),
                                                      tr('play away from home') if item['away'] else '', tr('last used') if item['selected'] else '') if part)
                for part in (label(name), label(detail, 'small')):
                    part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                    words.addWidget(part)
                line.addWidget(pick, 1)
                rename_, remove = (button(tr('Rename'), 'link', lambda item=item: self.window_.ask_name(item)),
                                   button(tr('Remove'), 'link', lambda item=item: self.window_.ask_remove(item)))
                rename_.setAccessibleName(tr('Rename {name} at {address}', name=name, address=host))
                remove.setAccessibleName(tr('Remove {name} at {address}', name=name, address=host))
                line.addWidget(rename_)
                line.addWidget(remove)
                self.saved.addWidget(holder)
        self.saved_box.setEnabled(not busy)

    def render_games(self, state, stage):
        games = state.get('games') or []
        self.game_box.setVisible(bool(games) and stage in ('ready', 'connecting', 'playing', 'reconnecting'))
        if games != self.games:
            self.games = games
            self.game.clear()
            self.game.addItem(tr('The PS5’s home screen'), '')
            for game in games:
                self.game.addItem(game['name'] + (' (PS4)' if game.get('platform') == 'ps4' else ''), game['id'])
        if not self.game.view().isVisible() and not (state['busy'] and self.window_.last_action == 'game'):
            self.game.setCurrentIndex(max(0, self.game.findData(state.get('game') or '')))

    def render_away(self, away, stage, user, busy):
        on, last = bool(away.get('configured')), self.window_.last_action
        local = self.window_.state['local']['enabled']
        self.away.setVisible(bool((away.get('available') or on) and user and stage not in ('find', 'trust')))
        self.away.head.setText(f"{tr('Play away from home')} · {tr('on') if on else tr('off')}")
        self.away_on.setVisible(not on)
        self.server_box.setVisible(not on)
        self.away_off.setVisible(on)
        self.away_on.setEnabled(not busy and not local and away.get('route') == 'home' and bool(away.get('available')))
        self.away_on.setText(tr('Turning on…') if busy and last == 'link_setup' else tr('Turn on'))
        self.away_off.setText(tr('Turning off…') if busy and last == 'link_off' else tr('Turn off'))
        if away.get('online') is False:
            connection = tr('waiting for your PS5')
        else:
            path = away.get('path')
            connection = tr('direct connection') if path == 'direct' else tr('through your server') if path == 'relay' else tr('connecting')
            if path and away.get('rtt_ms') is not None:
                connection += f" · {away['rtt_ms']} ms"
        if local:
            message = tr('Turn off local mode to play away from home.')
        elif not on:
            message = (tr('Play away from home is on for another of your PS5s. It works with one PS5 at a time: turning it on here moves it to this one.') + ' ' if away.get('elsewhere') else '')
            message += tr('Play from anywhere with an internet connection, through Orbit Link. Turn it on here, on your home network, once. Away from home, keep the PS5 on (not in Rest Mode) with the Upvo remote helper running.')
        elif away.get('route') == 'away':
            message = tr('Connected through Orbit Link · {connection}.', connection=connection)
        else:
            message = tr('On. Away from home, choose Start playing as usual.')
            if 'online' in away:
                message += ' ' + tr('Orbit Link: {connection}.', connection=connection)
        self.away_status.setText(message)


class PlaybackPage(Page):
    def __init__(self, window):
        super().__init__(window, '')
        add = lambda widget: self.body.addWidget(widget)
        add(text(tr('Picture of your own PS5'), 'heading'))
        add(text(tr('For when you play alone. With friends, the quality is under Friends, for everyone.'), 'small'))
        self.resolution = Segments([(value, f'{value}p') for value in (360, 540, 720, 1080)], tr('Resolution'))
        self.fps = Segments([(30, '30 fps'), (60, '60 fps')], tr('Frame rate'))
        self.codec = Segments([('h264', 'H.264'), ('hevc', 'HEVC')], tr('Video codec'))
        self.bitrate = Stepper(1, 50, .5, tr('Bitrate · Mbps'))
        self.picture = Segments([('fit', tr('Fit')), ('fill', tr('Fill')), ('stretch', tr('Stretch'))], tr('Picture'))
        self.rumble = Segments([('off', tr('Off')), ('weak', tr('Weak')), ('normal', tr('Normal')), ('strong', tr('Strong'))], tr('Rumble'))
        add(labelled(tr('Resolution'), self.resolution))
        add(labelled(tr('Frame rate'), self.fps))
        add(labelled(tr('Video codec'), self.codec, text(tr('HEVC (H.265) gives a sharper picture at the same bitrate. It needs more from computers that decode it without hardware help.'), 'small')))
        add(labelled(tr('Bitrate · Mbps'), self.bitrate))
        self.switches = {}
        self.switch('hardware_decoding', tr('Use hardware video decoding'), tr('Decodes on your graphics hardware when it can, and on the processor when it can’t.'))
        add(labelled(tr('Picture'), self.picture, text(tr('When the window or screen is a different shape from the picture: <strong>Fit</strong> shows all of it with black bars, <strong>Fill</strong> fills the window and crops the edges, <strong>Stretch</strong> stretches it to the window. In the player, <strong>Picture fit</strong> (B unless you changed it under Controls) switches between them.'), 'small')))
        self.group(tr('While playing'))
        self.apart = SwitchRow(tr('Open the screen in a separate window'), tr('Otherwise it opens here, inside Upvo remote. The button <strong>Separate window</strong> beside the screen changes it at any time.'))
        self.apart.box.clicked.connect(lambda *_: window.act('player_view', {'apart': self.apart.box.isChecked()}))
        add(self.apart)
        self.switch('fullscreen', tr('Start in full screen'), tr('<strong>Full screen</strong> beside the screen switches at any time.'))
        self.switch('sound', tr('Play the PS5’s sound on this computer'), tr('Turn it off to hear the game only from the TV. <strong>Sound</strong> in the player bar turns it on and off during a stream.'))
        self.switch('keyboard', tr('Type on the PS5 with this computer’s keyboard'), tr('When the PS5 asks for text, such as a search, a text box opens in the player. <strong>Enter</strong> sends it to the PS5; <strong>Esc</strong> switches to the PS5’s own keyboard.'))
        self.switch('remote_control', tr('Let other apps on this computer control the player'), tr('For automation tools: Upvo remote’s <code>control</code> command presses the controller’s buttons while you use another app. Only your user account can send them.'))
        self.switch('reconnect', tr('Reconnect after a network interruption'), tr('Up to 3 attempts. You can stop at any time.'))
        self.switch('power_off', tr('Turn the PS5 off when I stop playing'), tr('After you close the player or choose Stop, Upvo remote asks the PS5 to turn off. The jailbreak has to be loaded again the next time it is turned on.'))
        self.group(tr('Controller feedback'))
        add(labelled(tr('Rumble'), self.rumble))
        self.switch('triggers', tr('Adaptive triggers'), tr('The game’s trigger resistance on a DualSense.'))
        self.switch('haptics', tr('DualSense haptics over USB'), tr('With a USB cable, haptics play on the controller itself. Over Bluetooth they become rumble.'))
        self.group()
        line = row(spacing=16)
        self.save = button(tr('Save playback settings'), 'solid', self.send)
        line.addWidget(self.save)
        self.note = text('', 'small')
        line.addWidget(self.note, 1)
        self.body.addLayout(line)

    def switch(self, key, name, detail):
        made = SwitchRow(name, detail)
        self.switches[key] = made.box
        self.body.addWidget(made)

    def shown(self, state):
        settings = state['settings']
        for key in ('resolution', 'fps', 'codec', 'picture', 'rumble'):
            getattr(self, key).choose(settings[key])
        self.bitrate.set(settings['bitrate'] / 1000)
        self.apart.box.setChecked(state['view']['apart'])
        for key, box in self.switches.items():
            box.setChecked(settings[key] is True)

    def send(self):
        bitrate = self.bitrate.value()
        if not self.bitrate.field.complain('' if bitrate is not None else tr('Choose 1–50 Mbps, in steps of 0.5.')):
            return
        values = {key: getattr(self, key).value() for key in ('resolution', 'fps', 'codec', 'picture', 'rumble')}
        values.update({key: box.isChecked() for key, box in self.switches.items()}, bitrate=round(bitrate * 1000))
        self.window_.act('settings', values)

    def render_(self, state, busy):
        self.save.setEnabled(not busy)
        self.note.setText(tr('Playback settings can be changed after this operation stops.') if busy
                          else state.get('error') not in SETUP_ERRORS and self.window_.last_action == 'settings' and state.get('message') or tr('Applies to the next stream.'))


class ControlsPage(Page):
    """The player's keys and mouse, and what each controller button sends."""

    def __init__(self, window):
        super().__init__(window, '')
        add = lambda widget: self.body.addWidget(widget)
        add(text(tr('Mouse'), 'heading'))
        self.aim = SwitchRow(tr('Aim with the mouse'), tr('Moving the mouse moves the right stick. Click the video to start; F2 releases the mouse.'))
        add(self.aim)
        self.sensitivity = Stepper(1, 10, 1, tr('Mouse sensitivity'))
        add(labelled(tr('Mouse sensitivity'), self.sensitivity))
        self.group(tr('Keys'))
        add(text(tr('Choose a key, then press the new key or click a mouse button on it. Each action takes up to three. F1 always opens the controls guide and F2 releases the mouse.'), 'small'))
        self.note = text('', 'lilac')
        add(self.note)
        self.keymap, self.capture, self.capture_button, self.captured = controls.default_keymap(), None, None, 0
        self.key_rows = {}
        grid = QGridLayout()
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 2)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(8)
        for index, (action, name) in enumerate(controls.ACTIONS):
            grid.addWidget(text(tr(name), 'soft'), index, 0)
            holder = QWidget()
            holder.setObjectName('clear')
            self.key_rows[action] = row(holder, 6)
            grid.addWidget(holder, index, 1)
        self.body.addLayout(grid)

        self.group(tr('Controller'))
        self.pad_status = text(tr('Looking for a controller…'), 'soft')
        add(self.pad_status)
        self.live = QWidget()
        self.live.setObjectName('clear')
        self.live.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        line = row(self.live, 18)
        self.sticks = (Stick(tr('Left stick')), Stick(tr('Right stick')))
        self.triggers = (Level(tr('Left trigger')), Level(tr('Right trigger')))
        for stick in self.sticks:
            line.addWidget(stick)
        levels = column(spacing=10)
        levels.addStretch(1)
        for level in self.triggers:
            levels.addWidget(level)
        levels.addStretch(1)
        line.addLayout(levels)
        self.shake = button(tr('Test rumble'), '', lambda: window.act('controller_rumble'))
        line.addWidget(self.shake)
        line.addStretch(1)
        self.live.hide()
        add(self.live)
        add(text(tr('Each button of your controller sends the PS5 button chosen beside it, and its row lights up while you hold it. Buttons are named by where they sit, so the list fits a DualSense, an Xbox controller and a Switch controller alike. Sticks stay as they are.'), 'small'))
        names = controls.ACTION_NAMES | {'': controls.NOTHING}
        self.pads = {}
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        for index, (name, title, _) in enumerate(controls.PAD_BUTTONS):
            lamp, words, choice = Lamp(), text(tr(title), 'soft'), combo('compact')
            choice.setAccessibleName(tr(title))
            for action in controls.PAD_ACTIONS:
                choice.addItem(tr(names[action]), action)
            grid.addWidget(lamp, index, 0)
            grid.addWidget(words, index, 1)
            grid.addWidget(choice, index, 2)
            self.pads[name] = (lamp, words, tr(title), choice)
        self.body.addLayout(grid)
        self.group()
        line = row(spacing=16)
        self.save = button(tr('Save controls'), 'solid', self.send)
        line.addWidget(self.save)
        line.addStretch(1)
        self.body.addLayout(line)
        line = row(spacing=16)
        for words, action in ((tr('Reset keys'), self.reset_keys), (tr('Reset controller buttons'), self.reset_pad)):
            line.addWidget(button(words, 'link', action))
        line.addStretch(1)
        self.body.addLayout(line)
        self.saved_note = text('', 'soft')
        add(self.saved_note)
        self.saving = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)

    def shown(self, state):
        settings = state['settings']
        self.keymap = {action: list((settings.get('keys') or controls.default_keymap()).get(action, [])) for action, _ in controls.ACTIONS}
        self.aim.box.setChecked(settings.get('mouse_aim') is True)
        self.sensitivity.set(settings.get('mouse_sensitivity') or 5)
        self.show_pad_layout({**controls.default_pad(), **(settings.get('pad') or {})})
        self.say('')
        self.show_keys()
        # The controller check runs only while this screen is open.
        self.window_.act('controller_open')
        self.timer.start(PAD_MS)

    def left(self):
        self.stop_capture()
        if self.timer.isActive():
            self.timer.stop()
            self.window_.act('controller_close')

    def say(self, message):
        self.note.setText(message)
        self.saved_note.setText(message if not self.capture else '')

    # Keys

    def show_keys(self, only=None):
        for action, name in controls.ACTIONS:
            if only is None or action in only:
                self.show_row(action, tr(name))

    def show_row(self, action, name):
        line, keys = self.key_rows[action], self.keymap[action]
        empty(line)
        for index, key in enumerate(keys):
            waiting = self.capture == (action, index)
            written = controls.label(key)
            made = button(tr('Press a key…') if waiting else written, 'keyOn' if waiting else 'key', lambda index=index: self.start_capture(action, index))
            made.setAccessibleName(tr('Press the new key for {action}', action=name) if waiting else tr('{action}: {key}. Choose to change it', action=name, key=written))
            line.addWidget(made)
            if waiting:
                self.capture_button = made
            else:
                gone = button('×', 'key', lambda index=index: self.remove(action, index))
                gone.setStyleSheet('padding: 6px 9px; background: transparent; border-color: transparent;')
                gone.setAccessibleName(tr('Remove {key} from {action}', key=written, action=name))
                line.addWidget(gone)
        if len(keys) < controls.MAX_KEYS:
            waiting = self.capture == (action, len(keys))
            made = button(tr('Press a key…') if waiting else tr('+ Key'), 'keyOn' if waiting else 'key', lambda: self.start_capture(action, len(keys)))
            made.setAccessibleName(tr('Press a key for {action}', action=name) if waiting else tr('Add a key for {action}', action=name))
            line.addWidget(made)
            if waiting:
                self.capture_button = made
        line.addStretch(1)

    def remove(self, action, index):
        key = self.keymap[action].pop(index)
        self.say(tr('{key} removed from {action}.', key=controls.label(key), action=tr(controls.ACTION_NAMES[action])))
        QTimer.singleShot(0, lambda: self.show_keys((action,)))

    def start_capture(self, action, index):
        if time.monotonic() - self.captured < .3:
            return
        before, self.capture = self.capture, (action, index)
        self.say(tr('Press a key or click a mouse button for {action}. Click elsewhere to cancel.', action=tr(controls.ACTION_NAMES[action])))
        if before is None:
            QApplication.instance().installEventFilter(self)
        QTimer.singleShot(0, lambda: self.show_keys({action} | ({before[0]} if before else set())))

    def stop_capture(self):
        if self.capture is None:
            return
        action, self.capture, self.capture_button, self.captured = self.capture[0], None, None, time.monotonic()
        QApplication.instance().removeEventFilter(self)
        self.say('')
        QTimer.singleShot(0, lambda: self.show_keys((action,)))

    def assign(self, key):
        action, index = self.capture
        self.stop_capture()
        keys, name, written = self.keymap[action], tr(controls.ACTION_NAMES[action]), controls.label(key)
        if key in keys:
            self.say(tr('{key} is already set for {action}.', key=written, action=name))
            return
        moved = ''
        for other, used in self.keymap.items():
            if key in used:
                used.remove(key)
                moved = ' ' + tr('It no longer does {action}.', action=tr(controls.ACTION_NAMES[other]))
        keys[index:index + 1] = [key]
        self.say(tr('{action}: {key}.', action=name, key=written) + moved)
        QTimer.singleShot(0, self.show_keys)

    def eventFilter(self, watched, event):
        if self.capture is None:
            return False
        kind = event.type()
        if kind in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
            if kind == QEvent.Type.ShortcutOverride:
                event.accept()
                return True
            if not event.isAutoRepeat() and watched.isWidgetType():
                self.key_pressed(event)
            return True
        if kind == QEvent.Type.KeyRelease or kind == QEvent.Type.ContextMenu:
            return True
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick) and watched.isWidgetType():
            if watched is not self.capture_button:
                self.stop_capture()
                return False
            pressed = {Qt.MouseButton.LeftButton: 'MouseLeft', Qt.MouseButton.MiddleButton: 'MouseMiddle', Qt.MouseButton.RightButton: 'MouseRight'}.get(event.button())
            if pressed:
                self.assign(pressed)
            return True
        return False

    def key_pressed(self, event):
        key, held = event.key(), event.modifiers()
        system = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.AltModifier
        if held & system or key in (Qt.Key.Key_Control, Qt.Key.Key_Meta, Qt.Key.Key_Alt, Qt.Key.Key_AltGr):
            self.note.setText(tr('Ctrl, Alt and ⌘ stay with your computer’s shortcuts. Press another key.'))
        elif key == Qt.Key.Key_F1:
            self.note.setText(tr('F1 always opens the controls guide. Press another key.'))
        elif key == Qt.Key.Key_F2:
            self.note.setText(tr('F2 always releases the mouse. Press another key.'))
        else:
            found = next((name for name in sorted(controls.KEY_NAMES) if not name.startswith('Mouse') and key in qt_keys(name)), None)
            if found and not (key == Qt.Key.Key_Backtab):
                self.assign(found)
            else:
                self.note.setText(tr('That key can’t be used with Shift held. Press another key.') if held & Qt.KeyboardModifier.ShiftModifier
                                  else tr('That key can’t be used. Press another key.'))

    def reset_keys(self):
        self.stop_capture()
        self.keymap = controls.default_keymap()
        QTimer.singleShot(0, self.show_keys)
        self.say(tr('Default keys restored. Save to keep them.'))

    # Controller

    def show_pad_layout(self, layout):
        for name, (_, _, _, choice) in self.pads.items():
            choice.setCurrentIndex(max(0, choice.findData(layout[name])))

    def reset_pad(self):
        self.show_pad_layout(controls.default_pad())
        self.say(tr('Controller buttons are back as they come. Save to keep them.'))

    def poll(self):
        live = self.service.controller_state() or {}
        found = live.get('connected') is True
        link = {'usb': tr('USB cable'), 'wireless': 'Bluetooth' if live.get('kind') in ('ps5', 'ps4', 'switch') else tr('wireless')}.get(live.get('connection'), '')
        battery = live.get('battery')
        if live.get('streaming'):
            status = tr('A stream is open, so the controller is with the player. Stop the stream to check it here.')
        elif not found:
            status = tr('No controller found. Connect one with a USB cable or Bluetooth: it appears here by itself.')
        else:
            status = ' · '.join(part for part in (live.get('name') or tr('Controller'), link,
                                                  tr('battery {percent}%', percent=battery) if isinstance(battery, (int, float)) and not isinstance(battery, bool) else '') if part)
        if self.pad_status.text() != status:
            self.pad_status.setText(status)
        self.live.setVisible(found)
        self.shake.setEnabled(found and live.get('rumble') is True)
        sticks = found and live.get('sticks') or ((0, 0), (0, 0))
        triggers = found and live.get('triggers') or (0, 0)
        held = found and live.get('buttons') or ()
        for stick, position in zip(self.sticks, sticks):
            stick.move_to(position)
        for level, amount in zip(self.triggers, triggers):
            level.set(amount)
        for name, (lamp, words, title, _) in self.pads.items():
            lamp.set(name in held or (name == 'left_trigger' and triggers[0] > .3) or (name == 'right_trigger' and triggers[1] > .3))
            # A face button also gets the name printed on this controller.
            own = found and (live.get('labels') or {}).get(name)
            wanted = f'{title} · {own}' if own else title
            if words.text() != wanted:
                words.setText(wanted)

    def send(self):
        self.stop_capture()
        if self.window_.state['busy']:
            self.say(tr('Controls can be saved once the current operation ends.'))
            return
        sensitivity = self.sensitivity.value()
        if not self.sensitivity.field.complain('' if sensitivity is not None else tr('Choose a sensitivity from 1 to 10.')):
            return
        layout = {name: choice.currentData() for name, (_, _, _, choice) in self.pads.items()}
        self.saving = self.window_.act('settings', {'keys': self.keymap, 'mouse_aim': self.aim.box.isChecked(),
                                                    'mouse_sensitivity': int(sensitivity), 'pad': layout})
        if not self.saving:
            self.say(self.window_.notice[0])

    def render_(self, state, busy):
        self.save.setEnabled(not busy)
        if self.saving and not busy:
            self.saving = False
            self.say(state.get('message') if state.get('error') else tr('Controls saved for your next stream.'))


class SettingsPage(Page):
    def __init__(self, window):
        super().__init__(window, '')
        self.language = combo()
        self.language.setAccessibleName(tr('Language'))
        info = window.service.languages()
        self.language.addItem(tr('Same as this computer'), '')
        for code, name in info['languages']:
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(info['choice'])))
        self.language.activated.connect(lambda *_: window.set_language(self.language.currentData()))
        self.body.addWidget(labelled(tr('Language'), self.language))
        self.local = SwitchRow(tr('Local mode'), LOCAL_HELP() + ' ' + tr('Connect the PS5 and this computer to the same router, even if it has no internet.'))
        self.local.box.clicked.connect(lambda *_: window.act('local_mode', {'enabled': self.local.box.isChecked()}))
        self.body.addWidget(self.local)
        self.group(tr('Updates'))
        self.updates = SwitchRow(tr('Check for updates'), tr('Once a day, Upvo remote asks GitHub for its latest version. Nothing about you or your PS5 is sent.'))
        self.updates.box.clicked.connect(lambda *_: window.act('update_check', {'enabled': self.updates.box.isChecked()}))
        self.body.addWidget(self.updates)
        line = row(spacing=14)
        self.look = button(tr('Look for updates'), 'solid', self.look_or_install)
        line.addWidget(self.look)
        self.look_note = text('', 'soft')
        line.addWidget(self.look_note, 1)
        self.body.addLayout(line)
        self.versions = text('', 'small')
        self.body.addWidget(self.versions)
        self.body.addWidget(button(tr('Get PS5 helper'), 'link', window.save_helper), 0, Qt.AlignmentFlag.AlignLeft)
        self.body.addWidget(text(tr('Made with') + ' Orbit Play, chiaki-ng, Chiaki, chiaki-py, Momiji, FFmpeg, Qt', 'small'))

    def look_or_install(self):
        state = self.window_.state
        self.window_.act(('update_app' if state['self_update'] else 'open_update') if state.get('update') else 'update_look')

    def render_(self, state, busy):
        self.updates.box.setChecked(state['update_check'])
        newer, seen = state.get('update'), state['update_seen']
        self.look.setText(tr('Update now') if newer and state['self_update'] else tr('See what’s new') if newer else tr('Look for updates'))
        self.look.setEnabled(not busy and seen != 'looking')
        self.look_note.setText(tr('Upvo remote {version} is out. It also updates the helper on your PS5.', version=newer['version']) if newer else
                               {'looking': tr('Looking…'), 'current': tr('You have the latest version.'),
                                'failed': tr('No answer from GitHub. Check your internet connection.')}.get(seen, ''))
        if not (busy and self.window_.last_action == 'local_mode'):
            self.local.box.setChecked(state['local']['enabled'])
        self.local.box.setEnabled(not busy)
        firmware = ' · ' + tr('PS5 firmware {firmware}', firmware=state['firmware']) if state.get('firmware') else ''
        self.versions.setText(tr('App {app} · PS5 helper {helper}', app=state['version'], helper=state.get('helper_version') or tr('not verified')) + firmware)


class MainWindow(Backdrop):
    diagnosed = pyqtSignal(str, str)

    def __init__(self, service, name=''):
        load_fonts()
        super().__init__()
        self.service = service
        self.state = service.snapshot()
        self.last_action, self.notice, self.sheet, self.dismissed = '', ('', False), None, False
        self.asked, self.inviting = set(), None
        self.setWindowTitle('Upvo remote' + (f' · {name}' if name else ''))
        self.setWindowIcon(QIcon(str(ROOT / 'assets/brand/icon.png')))
        self.setStyleSheet(STYLE)
        self.resize(1180, 820)
        self.setMinimumSize(880, 620)
        self.outer = column(self)
        self.content = None
        self.stage, self.full, self.live = Stage(self), False, None
        self.stage.hide()
        service.inner = lambda: InnerPlayer(self.stage)
        self.diagnosed.connect(self.say_diagnosed)
        self.escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self, lambda: self.sheet.close() if self.sheet is not None else self.open('home'))
        self.build('home')
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(POLL_MS)

    def build(self, screen):
        """Every screen, in the interface language."""
        QApplication.instance().setLayoutDirection(Qt.LayoutDirection.RightToLeft if i18n.right_to_left() else Qt.LayoutDirection.LeftToRight)
        if self.content is not None:
            self.pages[self.screen].left()
            self.stage.setParent(self)      # a game goes on while the pages are made again
            self.stage.hide()
            self.outer.removeWidget(self.content)
            self.content.hide()
            self.content.deleteLater()
        self.content = QWidget()
        self.content.setObjectName('clear')
        self.outer.addWidget(self.content)
        # The name in the window's corner, in line with the rail; the rail halfway down the window.
        layout = QGridLayout(self.content)
        layout.setContentsMargins(18, 16, 22, 14)
        layout.setHorizontalSpacing(24)
        layout.setVerticalSpacing(10)
        layout.setColumnStretch(1, 1)
        layout.setRowStretch(2, 1)
        rail = self.rail = frame('rail')
        side = column(rail, 6, (10, 12, 10, 12))
        self.nav = {}
        for key, picture_name, name in SCREENS:
            self.nav[key] = NavButton(picture_name, tr(name), lambda key=key: self.open(key))
            side.addWidget(self.nav[key])
        self.nav['playback'] = self.nav['controls'] = self.nav['settings']
        layout.addWidget(rail, 0, 0, 4, 1, Qt.AlignmentFlag.AlignVCenter)
        self.top = QWidget()
        self.top.setObjectName('clear')
        top = row(self.top, 18)
        mark = self.mark = QLabel()
        ratio = self.devicePixelRatioF()
        mark.setPixmap(picture('orbit-play-wordmark.png', 214, ratio, crop=True))
        mark.setAccessibleName('Upvo remote')
        top.addWidget(mark)
        top.addStretch(1)
        self.clock = text('', 'clock', False)
        top.addWidget(self.clock)
        self.user = text('', 'pill', False)
        self.user.setMinimumHeight(38)
        top.addWidget(self.user)
        layout.addWidget(self.top, 0, 0, 1, 2)
        self.tabs = Segments([(key, tr(name)) for key, name in TABS], tr('Settings'))
        self.tabs.group.buttonClicked.connect(lambda *_: self.open(self.tabs.value()))
        self.tabs.setMaximumWidth(460)
        layout.addWidget(self.tabs, 1, 1, Qt.AlignmentFlag.AlignHCenter)
        self.pages = {'home': HomePage(self), 'stage': StagePage(self), 'console': ConsolePage(self), 'friends': FriendsPage(self), 'playback': PlaybackPage(self),
                      'controls': ControlsPage(self), 'settings': SettingsPage(self)}
        self.stack = QStackedWidget()
        self.stack.setObjectName('clear')
        for key, page in self.pages.items():
            self.stack.addWidget(page if key == 'stage' else Scroll(page, 1000 if key == 'home' else 760, high=key in UNDER_SETTINGS))
        self.stack.setStyleSheet('QStackedWidget { background: transparent; }')
        layout.addWidget(self.stack, 2, 1)
        self.foot = QWidget()
        self.foot.setObjectName('clear')
        main = column(self.foot, 8)
        layout.addWidget(self.foot, 3, 1)
        self.grid = layout
        self.message = text('', 'message')
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        line = row()
        line.addStretch(1)
        self.message.setMaximumWidth(740)
        line.addWidget(self.message, 100)
        line.addStretch(1)
        main.addLayout(line)
        foot = row(spacing=14)
        self.update_note = button('', 'link', lambda: self.act('open_update'))
        self.update_now = button('', 'link', self.update_app)
        foot.addWidget(self.update_note)
        foot.addWidget(self.update_now)
        foot.addStretch(1)
        main.addLayout(foot)
        self.screen = None
        self.open(screen)

    # Screens

    def open(self, screen):
        if screen != self.screen:
            if self.screen is not None:
                self.pages[self.screen].left()
            self.screen = screen
            self.notice = ('', False)
            self.stack.setCurrentIndex(list(self.pages).index(screen))
            if screen != 'stage':
                self.stack.currentWidget().verticalScrollBar().setValue(0)
            # No control starts out focused, except where a screen has an obvious first one.
            self.escape.setEnabled(screen != 'stage')       # it is a key of the game there
            self.pages[screen].setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            self.pages[screen].setFocus()
            self.pages[screen].shown(self.state)
        for key, _, _ in SCREENS:
            self.nav[key].setChecked(self.nav[key] is self.nav[screen])
        self.tabs.setVisible(screen in UNDER_SETTINGS)
        self.tabs.choose(screen)
        if screen != 'stage' and self.full:
            self.toggle_fullscreen()
        self.render_()

    def play(self):
        if self.state['cancellable']:
            self.act('stop')
        elif self.state['stage'] == 'ready':
            self.act('play')
        else:
            self.open('console')

    # The service

    def act(self, action, values=None):
        """Ask the service for something. False when it refused at once, with the reason shown."""
        self.notice = ('', False)
        if action not in ('stop', 'passcode', 'update_check', 'open_update', 'controller_open', 'controller_close', 'controller_rumble', 'room', 'room_screen', 'update_look') and not action.startswith(('friend', 'room_', 'player_view')):
            self.last_action = action
        try:
            self.service.start(action, values or {})
            accepted = True
        except FlowError as error:
            self.notice, accepted = (str(error), True), False
        self.refresh()
        return accepted

    def refresh(self):
        before = self.state['stage']
        self.state = self.service.snapshot()
        if self.state['stage'] == 'passcode' and before != 'passcode' and self.screen in ('home', 'stage'):
            self.open('console')
        self.follow()
        self.render_()

    def follow(self):
        """The Screen page is there while there is a game, and opens and closes with it."""
        live = StagePage.kind(self.state)
        self.nav['stage'].setVisible(live is not None)
        before, self.live = self.live, live
        if live and not before:
            self.open('stage')
        elif live is None and self.screen == 'stage' and self.state['stage'] != 'passcode':
            self.open('friends' if before == 'friend' and self.state['friend']['message'] else 'home')

    def playing_here(self, player):
        if player.preferences['fullscreen'] and not self.full:
            QTimer.singleShot(0, lambda: self.full or self.stage.player is not player or self.toggle_fullscreen())

    def toggle_fullscreen(self):
        """The game alone on the whole screen, or back among the pages."""
        on = not self.full
        if on and self.screen != 'stage':
            return
        self.full = on
        for part in (self.rail, self.top, self.foot):
            part.setVisible(not on)
        self.grid.setContentsMargins(*((0,) * 4 if on else (18, 16, 22, 14)))
        self.grid.setHorizontalSpacing(0 if on else 24)
        self.grid.setVerticalSpacing(0 if on else 10)
        self.pages['stage'].set_full(on)
        if on:
            self.was_maximized = self.isMaximized()
            self.showFullScreen()
        else:
            self.showMaximized() if self.was_maximized else self.showNormal()
        self.stage.settle()

    def changeEvent(self, event):
        super().changeEvent(event)
        # The window's own controls, such as the Mac's green button, leave full screen too.
        if event.type() == QEvent.Type.WindowStateChange and self.full and not self.isFullScreen() and self.isVisible():
            QTimer.singleShot(0, lambda: self.full and not self.isFullScreen() and self.toggle_fullscreen())

    def say(self, message, error=False):
        self.notice = (message, error)
        self.render_()

    def render_(self):
        state, busy = self.state, self.state['busy']
        self.pages[self.screen].render_(state, busy)
        self.user.setVisible(bool(state.get('user')))
        self.user.setText(state.get('user') or '')
        self.clock.setText(QLocale(i18n.language()).toString(QDateTime.currentDateTime().time(), QLocale.FormatType.ShortFormat))
        setup = state.get('error') in SETUP_ERRORS
        own, failed = self.notice
        # The passcode field and the settings screens show their own messages.
        if (self.screen == 'home' and not state.get('error') and not own) or state['stage'] == 'passcode':
            message = ''
        elif self.screen in ('friends', 'playback', 'controls', 'settings', 'stage'):
            message = own
        else:
            message = own if setup else own or state.get('message') or ''
        self.message.setVisible(bool(message))
        self.message.setText(message)
        rename(self.message, 'messageError' if message and (failed if own else bool(state.get('error')) and not setup) else 'message')
        newer = state.get('update')
        updating = busy and self.last_action == 'update_app'
        self.update_note.setVisible(bool(newer))
        self.update_now.setVisible(bool(newer and state['self_update']))
        if newer:
            self.update_note.setText(tr('Upvo remote {version} is out · See what’s new', version=newer['version']))
            self.update_now.setText((state.get('message') or tr('Updating…')) + (' · ' + tr('Stop') if state['cancellable'] else '') if updating
                                    else tr('Update failed · Try again') if state.get('error') and self.last_action == 'update_app' else tr('Update now'))
            self.update_now.setEnabled(not busy or updating)
        self.render_invite()
        waiting = [p for p in state['room']['people'] if p['waiting']]
        if self.sheet is not None and getattr(self.sheet, 'person', None) and self.sheet.person not in [p['id'] for p in waiting]:
            self.sheet.close()  # answered on the PS5
        new = next((p for p in waiting if p['id'] not in self.asked), None)
        if new and self.sheet is None:
            self.asked.add(new['id'])
            self.ask_friend(new)
        if state.get('preparation') and not busy and self.sheet is None and not self.dismissed:
            self.ask_preparation(state['preparation'])

    def update_app(self):
        self.act('stop' if self.state['busy'] and self.last_action == 'update_app' else 'update_app')

    def set_language(self, code):
        if self.act('language', {'code': code}):
            self.build('settings')

    # Questions

    def ask(self, title, width=560):
        self.sheet = Sheet(self, self.content, title, width)
        self.sheet.closed.connect(self.answered)
        return self.sheet

    def answered(self):
        self.sheet = None

    def ask_replace(self, values):
        state, sheet = self.state, self.ask(tr('Replace the PS5 helper'))
        old = state.get('helper_version')
        sheet.content.addWidget(text(tr('Upvo remote stops the helper running on your PS5 (version {old}), then sends and starts version {new}, the one included with this app.', old=old, new=state['version'])
                                     if old else tr('Upvo remote stops the helper running on your PS5, then sends and starts version {new}, the one included with this app.', new=state['version']), 'soft'))
        sheet.content.addWidget(text(tr('Nobody should be streaming from this PS5 or pairing with it while the helper is replaced.'), 'warning'))
        sheet.content.addWidget(text(tr('If Upvo remote asks for a code afterwards, enter the trust code shown on the PS5.'), 'soft'))
        sheet.buttons(tr('Replace helper'), lambda: (sheet.close(), self.act('replace', values)))
        sheet.open()

    def ask_name(self, console):
        sheet, host = self.ask(tr('Name this PS5')), console['host']
        sheet.content.addWidget(text(tr('A name for the PS5 at {address} in your list. Leave it empty to show the PS5’s own name.', address=host), 'soft'))
        field = Field(console.get('console_name') or 'PS5', 60)
        field.setText(console.get('name') or '')
        sheet.content.addWidget(labelled(tr('Name'), field, field.fault))

        def save():
            name = ' '.join(field.text().split())
            if field.complain('' if len(name) <= 40 else tr('Use a name of up to 40 characters.')):
                sheet.close()
                self.act('rename', {'host': host, 'name': name})
            else:
                sheet.place()
        field.returnPressed.connect(save)
        sheet.buttons(tr('Save name'), save)
        sheet.open()
        field.setFocus()
        field.selectAll()

    def ask_remove(self, console):
        sheet, host = self.ask(tr('Remove this PS5?')), console['host']
        sheet.content.addWidget(text(tr('{name} at {address} is removed from this computer, with its pairing. Your other PS5s stay. To use it again, find it and enter its trust code.',
                                        name=console_label(console), address=host), 'soft'))
        sheet.buttons(tr('Remove PS5'), lambda: (sheet.close(), self.act('remove', {'host': host})))
        sheet.open()

    def review(self, kind):
        self.dismissed = False
        self.act('review', {'kind': kind})

    def ask_preparation(self, preparation):
        state, restoring = self.state, preparation['kind'] == 'restore'
        creating = not restoring and bool(preparation.get('new_identity'))
        sheet = self.ask(tr('Restore account settings') if restoring else tr('Create a local account ID') if creating else tr('Set up Remote Play'), 620)
        add = sheet.content.addWidget
        add(text(tr('Experimental'), 'lilac'))
        add(text(tr('PS5 profile: {user}', user=state.get('user')), 'heading'))
        add(text(tr('Restore this profile’s backed-up account settings, including Remote Play settings.') if restoring
                 else tr('We’ll create a local account ID so this PS5 profile can use Remote Play.') if creating
                 else tr('We’ll enable Remote Play for this PS5 profile and keep its existing account ID.'), 'soft'))
        if restoring or creating:
            add(text(tr('The account ID will stay the same to protect newer saves.') if restoring
                     else tr('Creating this ID may make existing saves inaccessible. A new profile avoids risking existing saves.'), 'warning'))
        add(text(tr('Restart your PS5 and run Upvo remote again after restoring.') if restoring
                 else tr('We’ll back up the affected account settings. Profile and authentication files stay unchanged.') + ' '
                 + (tr('Upvo remote will prepare the live connection when you pair.') if state['firmware_tested']
                    else tr('After setup, restart your PS5 and run the helper again before pairing.')), 'soft'))
        agreed = SwitchRow(tr('I have backed up my saves and want to restore these settings.') if restoring
                           else tr('I understand the risk to existing saves and want to continue.') if creating
                           else tr('I have backed up my saves and want to enable Remote Play.'))
        add(agreed)
        sheet.buttons(tr('Restore settings') if restoring else tr('Create local ID') if creating else tr('Enable Remote Play'),
                      lambda: agreed.box.isChecked() and (sheet.close(), self.act(preparation['kind'], {'confirmed': True})))
        sheet.confirm.setEnabled(False)
        agreed.box.toggled.connect(sheet.confirm.setEnabled)
        self.dismissed = True
        sheet.open()

    # Friends

    def ask_invite(self):
        """What a friend types to join, for the same network and for anywhere else."""
        sheet, host = self.ask(tr('Invite a friend')), self.state.get('host') or ''
        sheet.content.addWidget(text(tr('Your friend opens Upvo remote, chooses Join a friend and types this code, from anywhere. You still choose who comes in.'), 'soft'))
        far = QLabel('')
        far.setObjectName('code')
        far.setStyleSheet('font-size: 40px; color: #CDB4FF; letter-spacing: 3px;')
        far.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.invite_note = text('', 'small')
        self.invite_code = far
        sheet.content.addWidget(far)
        sheet.content.addWidget(self.invite_note)
        sheet.content.addWidget(text(tr('Without internet, on the same network, they type {address} instead.', address=host), 'small'))
        line = row(spacing=14)
        self.invite_copy = button(tr('Copy the code'), 'solid', lambda: QApplication.clipboard().setText(far.text()))
        line.addWidget(self.invite_copy)
        line.addWidget(button(tr('Close'), 'link', sheet.close))
        line.addStretch(1)
        sheet.content.addLayout(line)
        self.inviting = sheet
        self.render_invite()
        sheet.open()

    def render_invite(self):
        if self.sheet is None or self.sheet is not self.inviting:
            return
        room = self.state['room']
        shown = json.dumps([room['code'], room['code_failed']])
        if shown == getattr(self.sheet, 'invite', None):
            return
        self.sheet.invite = shown
        self.invite_code.setVisible(bool(room['code']))
        self.invite_code.setText(room['code'])
        self.invite_copy.setEnabled(bool(room['code']))
        self.invite_note.setText(tr('One friend for each code: when it is used, the next one appears here.') if room['code']
                                 else tr('Your PS5 couldn’t get a code. Check its internet connection.') if room['code_failed'] else tr('Getting a code…'))
        if self.sheet.isVisible():
            self.sheet.place()

    def ask_friend(self, person):
        """Somebody asks to join: the question comes to whatever screen is open."""
        sheet = self.ask(tr('{name} wants to join', name=person['name']))
        sheet.content.addWidget(text(tr('They get a controller of their own on your PS5. You can take it back or remove them at any time.'), 'soft'))
        line = row(spacing=14)

        def answer(order):
            sheet.close()
            self.act('room', {'id': person['id'], 'do': order})
        line.addWidget(button(tr('Allow'), 'solid', lambda: answer('allow')))
        line.addWidget(button(tr('Refuse'), '', lambda: answer('remove')))
        line.addWidget(button(tr('Later'), 'link', sheet.close))
        line.addStretch(1)
        sheet.content.addLayout(line)
        sheet.person = person['id']
        sheet.open()
        QApplication.alert(self)

    # Files

    def save_helper(self):
        payload = ROOT / 'resources/orbit-play.elf'
        if not payload.is_file():
            self.say('Run make helper from the Upvo remote repository root to build and copy the PS5 helper.', True)
            return
        name, _ = QFileDialog.getSaveFileName(self, tr('Get PS5 helper'), str(Path.home() / 'orbit-play.elf'), 'ELF (*.elf)')
        if not name:
            return
        try:
            Path(name).write_bytes(payload.read_bytes())
        except OSError as error:
            self.say(str(error.strerror or error), True)
            return
        self.say(tr('Saved orbit-play.elf. You only need it to run the helper yourself: My PS5 → Start helper on PS5 sends it for you.'))

    def save_diagnostics(self):
        name, _ = QFileDialog.getSaveFileName(self, tr('Export diagnostics'), str(Path.home() / 'upvo-remote-diagnostics.json'), 'JSON (*.json)')
        if not name:
            return

        def write():
            # Reads the helper's log from the PS5, so it never holds up the window.
            try:
                Path(name).write_text(json.dumps(self.service.diagnostics(), indent=2) + '\n', encoding='utf-8')
                fault = ''
            except OSError as error:
                fault = str(error.strerror or error)
            self.diagnosed.emit(fault, name)
        threading.Thread(target=write, daemon=True).start()

    def say_diagnosed(self, fault, name):
        self.say(fault or tr('Diagnostics exported without addresses, names, account IDs, PINs or pairing keys.'), bool(fault))

    def closeEvent(self, event):
        self.pages[self.screen].left()
        self.timer.stop()
        self.service.inner = None
        self.stage.shut()
        super().closeEvent(event)
