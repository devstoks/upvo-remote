"""Playing on a friend's PS5, and letting friends into your own.

A friend asks with a name; the PS5 shows it and somebody there, or on a computer the PS5 trusts,
says yes. From then on the friend has a controller of their own on that PS5 (Channel), and the
picture when nobody else is using Remote Play (Guest). What each friend may use is enforced by
the PS5's helper (ps5/payload/room.c); this side only follows it.
"""
import json
import re
import socket
import struct
import subprocess
import sys
import threading
import time
from urllib.parse import quote

from . import link
from .helper import PORT, FlowError, lan_address
from . import i18n
from .i18n import N_, tr

NAME = 24
CODE = re.compile(r'[A-Z0-9]{2,8}(?:-[A-Z0-9]{2,8})+|[A-Z0-9]{8,16}')
BITS = {'create': 0x1, 'l3': 0x2, 'r3': 0x4, 'options': 0x8, 'up': 0x10, 'right': 0x20, 'down': 0x40, 'left': 0x80,
        'l1': 0x400, 'r1': 0x800, 'triangle': 0x1000, 'circle': 0x2000, 'cross': 0x4000, 'square': 0x8000,
        'ps': 0x10000, 'touchpad': 0x100000}
PAD, KEYS, MOUSE = range(3)
ALLOW = {'pad': 1, 'keys': 2, 'mouse': 4}
KEEP_ALIVE = .5


def player_name(value):
    """The name friends see: one short line. '' when it can't be one."""
    if not isinstance(value, str):
        return ''
    value = ' '.join(value.split())
    return value if value.isprintable() and len(value) <= NAME else ''


def axis(value):
    """A stick from -32767..32767 as the PS5's 0..255, with 128 at rest."""
    return max(0, min(255, 128 + round(value * 127 / 32767)))


class Channel:
    """One friend's controller on the PS5, over one connection that comes back by itself."""

    def __init__(self, address, port, ticket, closed=None):
        self.address, self.port, self.ticket, self.closed = address, port, ticket, closed
        self.lock = threading.Condition()
        self.state = [[0, 128, 128, 128, 128, 0, 0] for _ in range(3)]
        self.changed = set()
        self.allowed, self.pad = 7, 'making'
        self.connected = self.gone = self.stopping = False
        self.socket = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def set(self, source, state):
        """A whole state: buttons, four stick axes and two triggers."""
        with self.lock:
            if self.state[source] != state:
                self.state[source] = list(state)
                self.changed.add(source)
                self.lock.notify_all()

    def stop(self):
        with self.lock:
            self.stopping = True
            made = self.socket
            self.lock.notify_all()
        if made is not None:
            try:
                made.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if self.thread.ident and self.thread is not threading.current_thread():
            self.thread.join(timeout=3)

    def _open(self):
        """The connection, or None when the PS5 no longer knows this friend."""
        made = socket.create_connection((self.address, self.port), timeout=5)
        try:
            made.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            made.sendall((f'POST /v1/room/play HTTP/1.1\r\nHost: {self.address}:{self.port}\r\nX-Orbit-Play-Client: 1\r\n'
                          f'Authorization: Bearer {self.ticket}\r\n\r\n').encode('ascii'))
            head = b''
            while not head.endswith(b'\r\n\r\n'):
                got = made.recv(1)
                if not got or len(head) > 2048:
                    raise OSError('no answer')
                head += got
            status = head.split(b' ', 2)[1:2]
            if status == [b'101']:
                return made
            if status in ([b'404'], [b'401'], [b'403']):
                made.close()
                return None
            raise OSError('refused')
        except BaseException:
            made.close()
            raise

    def _run(self):
        while not self.stopping:
            try:
                made = self._open()
            except OSError:
                with self.lock:
                    self.lock.wait_for(lambda: self.stopping, 1)
                continue
            if made is None:
                self.gone = True
                break
            with self.lock:
                self.socket, self.connected = made, True
                self.changed = {PAD, KEYS, MOUSE}
            listener = threading.Thread(target=self._listen, args=(made,), daemon=True)
            listener.start()
            self._send(made)
            made.close()
            listener.join(timeout=3)
            with self.lock:
                self.socket, self.connected = None, False
                self.lock.wait_for(lambda: self.stopping, .3)
        if self.gone and self.closed is not None:
            self.closed()

    def _send(self, made):
        try:
            while True:
                with self.lock:
                    self.lock.wait_for(lambda: self.changed or self.stopping or not self.connected, KEEP_ALIVE)
                    if self.stopping or not self.connected:
                        return
                    sources, self.changed = self.changed or {PAD}, set()
                    data = b''.join(b'U' + struct.pack('<BI6B', source, *self.state[source]) for source in sorted(sources))
                made.sendall(data)
        except OSError:
            pass

    def _listen(self, made):
        """What the PS5 says: what this friend may use, and how their controller is."""
        made.settimeout(6)
        data = b''
        try:
            while True:
                got = made.recv(64)
                if not got:
                    break
                data += got
                while len(data) >= 4:
                    word, data = data[:4], data[4:]
                    if word[:1] == b'U':
                        self.allowed, self.pad = word[1], {1: 'live', 2: 'failed'}.get(word[2], 'making')
        except OSError:
            pass
        with self.lock:
            self.connected = False
            self.lock.notify_all()
        try:
            made.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class Presses:
    """Takes the player's inputs as Chiaki's session would (press_cross, set_left…) and gives
    them to the friend's controller. `other` answers everything that is not an input."""

    def __init__(self, channel, source, other=None):
        self._channel, self._source, self._other = channel, source, other
        self._held = set()
        self._axes = [128, 128, 128, 128, 0, 0]

    def _push(self):
        self._channel.set(self._source, [sum(BITS[name] for name in self._held), *self._axes])

    def _button(self, name, down):
        (self._held.add if down else self._held.discard)(name)
        self._push()

    def __getattr__(self, name):
        kind, _, action = name.partition('_')
        if kind in ('press', 'release') and action in BITS:
            return lambda: self._button(action, kind == 'press')
        if self._other is None:
            raise AttributeError(name)
        return getattr(self._other, name)

    def set_left(self, x, y):
        self._axes[0:2] = axis(x), axis(y)
        self._push()

    def set_right(self, x, y):
        self._axes[2:4] = axis(x), axis(y)
        self._push()

    def set_l2(self, depth):
        self._axes[4] = max(0, min(255, int(depth)))
        self._push()

    def set_r2(self, depth):
        self._axes[5] = max(0, min(255, int(depth)))
        self._push()

    # Motion and touch stay with the friend: the PS5's virtual controller has neither.
    def set_accelerometer(self, *_): pass
    def set_gyroscope(self, *_): pass
    def set_orientation(self, *_): pass
    def start_touch(self, *_): return -1
    def set_touch(self, *_): pass
    def stop_touch(self, *_): pass
    def send_feedback_state(self): pass


class FriendSession:
    """A stream whose inputs go to the friend's own controller instead of the owner's profile."""

    def __init__(self, session, channel):
        self._session, self.channel = session, channel
        # cp_session stays the engine's own: the picture, the sound and the rumble come from it.
        self.pad = Presses(channel, PAD, session.cp_session)
        self.keys, self.mouse = Presses(channel, KEYS), Presses(channel, MOUSE)

    def __getattr__(self, name):
        return getattr(self._session, name)


def pad_state(reading, layout):
    """What the controller check reads (controller_check.py), through the user's button layout."""
    held, triggers = set(), {'l2': 0, 'r2': 0}
    for name in reading.get('buttons') or ():
        held.add(layout.get(name))
    for name, depth in zip(('left_trigger', 'right_trigger'), reading.get('triggers') or ()):
        action = layout.get(name)
        if action in triggers:
            triggers[action] = max(triggers[action], round(depth * 255))
        elif depth > .5:
            held.add(action)
    for name in triggers:
        if name in held:
            triggers[name] = 255
    sticks = [axis(value * 32767) for stick in reading.get('sticks') or ((0, 0), (0, 0)) for value in stick]
    return [sum(BITS[name] for name in held if name in BITS), *sticks, triggers['l2'], triggers['r2']]


def make_guest(store, owner):
    """The part of a visit that streams: the app's own connection to a PS5, kept in a folder of
    its own so a friend's PS5 never mixes with yours."""
    from .service import Service

    class Guest(Service):
        ticket = None

        def make_player(self):
            return owner.make_player()

        def _stream_request(self, registration):
            address, port = self.helper.via or (self.helper.host, PORT)
            settings = dict(self.preferences, keyboard=False, remote_control=False, power_off=False)
            return dict(super()._stream_request(registration), settings=settings,
                        friend={'address': address, 'port': port, 'ticket': self.ticket})

        def _request_passcode(self, process, incorrect):
            raise FlowError('friend_passcode', tr('This PS5 profile has a login passcode. Ask your friend to remove it or to use another profile.'))

        def _load_games(self):
            self.games = []

        def check_helper_version(self):
            """A friend's PS5 may have another version: what counts is that it lets people in."""
            try:
                super().check_helper_version()
            except FlowError as failure:
                if failure.code != 'version_mismatch':
                    raise

        def watch(self):
            """The screen as the PS5 passes it on to everyone. Where that can't be done there, the
            stream straight from the PS5, which only one person can have."""
            why = self.watch_shared()
            if why in ('connection', 'pairing', 'decoder'):
                self.record('friend_screen', 'direct', code=why)
                self.watch_alone()
            elif why:
                raise FlowError('screen_' + why, tr(SCREEN[why]) if why in SCREEN else '')

        def watch_shared(self):
            """Runs the player. None when this person closed it, or why there is no screen."""
            self.cancel.clear()
            with self.lock:
                self.state.update(stage='connecting', message='')
            address, port = self.helper.via or (self.helper.host, PORT)
            settings = dict(owner.preferences, keyboard=False, remote_control=False, power_off=False)
            process = owner.make_player()
            why = ['connection']

            def read():
                for line in process.stdout:
                    line = line.strip()
                    if line == 'ORBIT_PLAY_CONNECTED':
                        why[0] = None
                        with self.lock:
                            self.state['stage'] = 'playing'
                    elif line.startswith('UPVO_SCREEN:'):
                        why[0] = line.split(':')[1] if line.split(':')[1] in SCREEN_REASONS else 'connection'
            reader = threading.Thread(target=read, daemon=True)
            try:
                process.stdin.write(json.dumps({'action': 'watch', 'settings': settings, 'language': i18n.language(), 'sharp': owner.view['sharp'], 'light': owner.view['light'],
                                                'friend': {'address': address, 'port': port, 'ticket': self.ticket}}) + '\n')
                process.stdin.flush()
                reader.start()
                while process.poll() is None:
                    self.check_cancel()
                    self.cancel.wait(.1)
                reader.join(timeout=3)
                return why[0] if process.returncode else None
            finally:
                self._terminate(process)
                if reader.ident:
                    reader.join(timeout=3)
                process.stdin.close()
                process.stdout.close()
                with self.lock:
                    self.state.update(stage='ready', message='')

        def watch_alone(self):
            self.cancel.clear()
            self.preferences = dict(owner.preferences, power_off=False)
            self.refresh()
            if not self.saved.get('registration'):
                self.pair({})
            self.busy = True
            try:
                self.play({})
            finally:
                self.busy = False
    return Guest(store, helper_factory=owner.helper_factory)


SCREEN_REASONS = ('ended', 'busy', 'setup', 'passcode', 'pairing', 'connection', 'off', 'decoder')
SCREEN = {
    'ended': N_('The screen stopped. Your controller still works; you can open the screen again.'),
    'busy': N_('The owner is streaming straight from this PS5. Once they close their player and open it again, everyone sees the screen.'),
    'setup': N_('Your friend still has to set up Remote Play on this PS5. Your controller still works.'),
    'passcode': N_('This PS5 profile has a login passcode. Ask your friend to remove it or to use another profile.'),
    'off': N_('Your friend is not showing the screen now. Your controller still works.'),
}
NOT_READY = ('remote_play_disabled', 'activation_required', 'setup_unavailable', 'recovery_required')


class Visit:
    """Your visit to a friend's PS5: asking, waiting for their answer, then playing."""
    PLACE = '10.255.255.254'    # stands for a PS5 reached with a code, whose address is not known

    def __init__(self, service):
        self.service = service
        self.lock = threading.RLock()
        self.guest_ = self.channel = self.keys = None
        self.cancel = threading.Event()
        self.thread = None
        self.watching = False
        self.moving = self.keeping = False      # the picture goes to its other place; it closes and the visit goes on
        self.state = self._blank()

    @staticmethod
    def _blank(message='', error=False):
        return {'stage': 'out', 'message': message, 'error': error, 'chosen': None, 'own': False, 'blocked': False}

    def say(self, **values):
        with self.lock:
            self.state.update(values)

    def snapshot(self):
        saved = self.service.saved.get('friend')
        saved = saved if isinstance(saved, dict) else {}
        with self.lock:
            state, channel, guest = dict(self.state), self.channel, self.guest_
        state.update(name=player_name(self.service.saved.get('player')), last=str(saved.get('address') or '')[:15],
                     again=saved.get('away') is True, allowed=7, pad='making', connected=False, picture=None)
        if channel is not None:
            state.update(allowed=channel.allowed, pad=channel.pad, connected=channel.connected)
        if self.watching and guest is not None:
            stage = guest.state['stage']
            state['picture'] = 'open' if stage == 'playing' else 'opening'
            state['message'] = guest.state.get('message') or '' if stage in ('reconnecting', 'pairing') else ''
            if stage == 'playing':
                state['connected'], state['pad'] = True, 'live'
        return state

    def active(self):
        with self.lock:
            return self.state['stage'] != 'out'

    def guest(self):
        if self.guest_ is None:
            from .storage import Store
            self.guest_ = make_guest(Store(self.service.store.path / 'friend'), self.service)
        return self.guest_

    def act(self, action, values):
        if action == 'friend_firewall':
            self.firewall()
        elif action == 'friend_leave':
            self.leave()
        elif action == 'friend_picture':
            self.open_picture()
        elif action == 'friend_pad':
            self.say(chosen='pad', message='', error=False)
        elif action == 'friend_picture_stop':
            self.close_picture()
        elif action == 'friend_picture_off':
            self.keeping = self.watching
            self.close_picture()
        elif action == 'friend_join':
            self.join(values)

    def firewall(self):
        try:
            asked = link.allow_through_firewall()
        except (OSError, ValueError, AttributeError):
            asked = False
        self.say(error=not asked, message=tr('Windows Firewall lets Upvo remote through now. Ask to join again.') if asked else
                 tr('Windows did not allow the change. Choose Yes when it asks.'))

    def ready_for_windows(self):
        """Before Orbit Link first runs here: Windows would otherwise ask by itself, in words that sound
        like a threat, and a no or a closed window then blocks it for good. Asked once for each place the
        app is in; without it the friend still tries, as answers to what this computer sends come in anyway."""
        if sys.platform != 'win32':
            return
        try:
            place, state = str(link.node_path()), link.firewall()[0]
            if state == 'open' or (state == 'none' and self.service.saved.get('firewall_asked') == place):
                return
            self.say(message=tr('Windows will ask once whether Upvo remote may use the network. Choose Yes.'))
            self.service.saved['firewall_asked'] = place
            self.service._save()
            self.service.record('firewall', 'allowed' if link.allow_through_firewall() else 'refused')
        except (OSError, ValueError, AttributeError, ImportError):
            self.service.record('firewall', 'unknown')

    # Asking

    def join(self, values):
        name, target = player_name(values.get('name')), values.get('target')
        if not name:
            raise FlowError('friend_name', tr('Choose a name of up to {limit} characters, so your friend knows it is you.', limit=NAME))
        target = ''.join(target.split()) if isinstance(target, str) else ''
        again = values.get('again') is True
        host = None
        if not again:
            if CODE.fullmatch(target.upper()) and not re.fullmatch(r'[0-9.]+', target):
                target = target.upper()
            elif re.fullmatch(r'[0-9.]+', target):
                try:
                    host = lan_address(target)
                except FlowError:
                    raise FlowError('friend_target', tr('That address only works on your friend’s own network. From anywhere, type the code on their TV instead.')) from None
            else:
                raise FlowError('friend_target', tr('Type the code shown on your friend’s TV.'))
        with self.lock:
            if self.state['stage'] != 'out':
                return
            if self.service.busy:
                raise FlowError('busy', tr('Stop playing on your own PS5 first.'))
            self.cancel.clear()
            self.state = {**self._blank(tr('Looking for your friend’s PS5…')), 'stage': 'connecting'}
        with self.service.lock:
            self.service.saved['player'] = name
        self.service._save()
        self.thread = threading.Thread(target=self._visit, args=(name, host, None if again else target), daemon=True)
        self.thread.start()

    def join_own(self):
        """This computer's own PS5, together with the friends there: with a controller and the
        shared screen like theirs, and without asking, as the PS5 trusts this computer."""
        helper = self.service.helper
        with self.lock:
            if self.state['stage'] != 'out' or helper is None:
                return
            self.cancel.clear()
            self.state = {**self._blank(tr('Joining your friends…')), 'stage': 'connecting', 'own': True, 'chosen': 'screen'}
        name = player_name(self.service.saved.get('player')) or player_name(self.service.state.get('user')) or 'PS5'
        self.thread = threading.Thread(target=self._visit, args=(name, helper.host, None, helper), daemon=True)
        self.thread.start()

    def check(self):
        if self.cancel.is_set():
            raise FlowError('cancelled', '')

    def _visit(self, name, host, code, own=None):
        guest, message, error, ticket = self.guest(), '', False, None
        try:
            guest.cancel.clear()
            if own is not None:
                guest.route, guest.helper = self.service.route or 'home', guest.helper_factory(host, own.token)
                guest.helper.via = getattr(own, 'via', None)
            elif host:
                guest.route, guest.helper = 'home', guest.helper_factory(host, '')
            else:
                self._reach(guest, code)
            self._health(guest)
            ticket = self._ask(guest, name)
            if own is None:
                self.service.saved['friend'] = {'address': host} if host else {'away': True}
                self.service._save()
            guest.ticket = guest.helper.token = ticket
            self.say(stage='waiting', message='')
            misses = 0
            while True:
                self.check()
                try:
                    me = guest.helper.request('GET', '/v1/room/me')
                    misses = 0
                    if me.get('state') == 'in':
                        break
                except FlowError as failure:
                    if failure.code == 'room_gone':
                        raise FlowError('friend_refused', tr('Your friend did not let you in this time.')) from None
                    misses += 1
                    if failure.code != 'unreachable' or misses > 5:
                        raise
                self.cancel.wait(.4)
            self._play(guest)
        except FlowError as failure:
            message, error = str(failure), failure.code != 'cancelled'
            self.service.record('friend', 'stopped' if failure.code == 'cancelled' else 'failed', code=failure.code)
        except Exception:
            message, error = tr('Upvo remote could not finish. Try again.'), True
            self.service.record('friend', 'internal')
        finally:
            self._finish(guest, ticket, message, error, own is not None)

    def _reach(self, guest, code):
        """A PS5 somewhere else: into its network with the friend code, or again as last time."""
        # The two networks use the same ports on this computer, one at a time.
        self.service.link_node.stop()
        self.ready_for_windows()
        self.say(message=tr('Connecting to your friend’s PS5 over the internet…'))
        guest._link_running()
        if code is not None:
            if guest.link_node.status().get('configured'):
                guest.link_node.act('leave', {})
            guest.saved.pop('link', None)
            if not guest.link_node.act('setup', {'server': link.PUBLIC_SERVER, 'code': code}):
                raise FlowError('friend_code', tr('That friend code didn’t work. Each code works once and for a short time: ask your friend for a new one.'))
            deadline = time.monotonic() + 15
            while True:
                self.check()
                console = next((p for p in guest.link_node.status().get('peers') or [] if p.get('kind') == 'ps5'), None)
                if console and isinstance(console.get('key'), str):
                    break
                if time.monotonic() >= deadline:
                    raise FlowError('friend_code', tr('Your friend’s PS5 did not appear. Ask them to keep Upvo remote open on it, then try again.'))
                self.cancel.wait(.3)
            guest.saved['link'] = {'host': self.PLACE, 'key': console['key']}
            guest._save()
        saved = guest.saved_link(self.PLACE)
        if saved is None:
            raise FlowError('friend_code', tr('Ask your friend for a friend code.'))
        try:
            guest._link_reach(saved['key'])
        except FlowError as failure:
            detail = link.way(guest.link_node.status()) if guest.link_node.running() else ''
            self.say(blocked=failure.code == 'away_blocked')
            self.service.record('friend_path', 'failed', code=failure.code)
            blocked = tr('The code worked, but your internet and your friend’s could not connect directly. On the router where the PS5 is, your friend can turn on UPnP or forward UDP port 41701 to the PS5. Or try from another network.') + (f' [{detail}]' if detail else '')
            raise {'away_offline': FlowError('friend_offline', tr('Your friend’s PS5 is not online. It has to be on, connected and with Upvo remote open.')),
                   'away_blocked': FlowError('friend_blocked', blocked),
                   'link_removed': FlowError('friend_code', tr('You are no longer on that PS5’s list. Ask your friend for a new friend code.'))}.get(failure.code, failure) from None
        guest.helper = guest.helper_factory(self.PLACE, '')
        guest.helper.via, guest.route = ('127.0.0.1', PORT), 'away'

    def _health(self, guest):
        for attempt in range(24 if guest.route == 'away' else 1):
            self.check()
            try:
                return guest.check_helper_version()
            except FlowError as failure:
                if failure.code != 'unreachable':
                    raise
                if guest.route == 'home':
                    raise FlowError('unreachable', tr('No PS5 with Upvo remote answered at this address. Check the address on the TV and that you are both on the same network.')) from None
            self.cancel.wait(.3)
        raise FlowError('unreachable', tr('Your friend’s PS5 is online but did not answer. Try again in a moment.'))

    @staticmethod
    def _ask(guest, name):
        try:
            ticket = guest.helper.request('POST', '/v1/room/ask', extra={'X-Upvo-Name': quote(name, safe='')}).get('ticket')
        except FlowError as failure:
            if failure.code in ('locked', 'route', 'helper'):
                raise FlowError('friend_old', tr('That PS5 runs an older Upvo remote helper, without friends. It needs the new one.')) from None
            raise
        if not isinstance(ticket, str) or not re.fullmatch(r'[0-9a-f]{64}', ticket):
            raise FlowError('protocol', tr('The helper returned an unexpected response.'))
        return ticket

    # Playing

    def _play(self, guest):
        """Holds the controller on the PS5 until the visit ends. The picture, when open, has the
        controller itself: the player's window is where the friend is then."""
        address, port = guest.helper.via or (guest.helper.host, PORT)
        self.say(stage='in', message='')
        self.service.view['controls'] = True
        if self.state['chosen'] == 'screen':
            self.open_picture()
        while True:
            self.check()
            if self.watching:
                self.cancel.wait(.1)
                continue
            channel = Channel(address, port, guest.ticket).start()
            with self.lock:
                self.channel, self.keys = channel, Presses(channel, KEYS)
            try:
                asked = 0
                while not self.watching:
                    self.check()
                    if channel.gone:
                        raise FlowError('friend_removed', tr('You were taken out of this PS5.'))
                    if time.monotonic() - asked > 1:
                        asked = time.monotonic()
                        self.service.probe.start()
                    channel.set(PAD, pad_state(self.service.probe.read() if self.service.view['controls'] else {}, self.service.preferences['pad']))
                    time.sleep(.008)
            finally:
                with self.lock:
                    self.channel = self.keys = None
                channel.stop()
                self.service.probe.stop()

    def open_picture(self):
        with self.lock:
            if self.state['stage'] != 'in' or self.watching:
                return
            self.watching = True
            self.state.update(message='', error=False, chosen='screen')
        threading.Thread(target=self._picture, daemon=True).start()

    def close_picture(self):
        if self.watching:
            self.guest_.cancel.set()

    def move_picture(self):
        if self.watching:
            self.moving = True
            self.guest_.cancel.set()

    def _picture(self):
        guest = self.guest_
        try:
            while True:
                try:
                    guest.watch()
                    break
                except FlowError as failure:
                    if failure.code != 'cancelled' or not self.moving or self.cancel.is_set():
                        raise
                finally:
                    self.moving = False
        except FlowError as failure:
            code = failure.code
            if code != 'cancelled':
                self.say(error=True, message=(
                    tr('Somebody else is already using the picture on this PS5. Your controller still works.') if code == 'busy' else
                    tr('Your friend still has to set up Remote Play on this PS5. Your controller still works.') if code in NOT_READY else
                    '' if code in ('locked', 'unreachable') else str(failure)), chosen='pad')
            self.service.record('friend_picture', 'stopped' if code == 'cancelled' else 'failed', code=code)
        except Exception:
            self.say(error=True, chosen='pad', message=tr('The picture could not be opened. Your controller still works.'))
            self.service.record('friend_picture', 'internal')
        finally:
            self.watching, keeping, self.keeping = False, self.keeping, False
            # Closing one's own player is leaving; a friend goes on with the controller.
            if self.state['own'] and not self.state['error'] and not keeping:
                self.leave()
            elif self.state['chosen'] == 'screen':
                self.say(chosen='pad')

    # Leaving

    def leave(self):
        self.cancel.set()
        if self.guest_ is not None:
            self.guest_.cancel.set()

    def _finish(self, guest, ticket, message, error, own=False):
        guest.cancel.set()
        deadline = time.monotonic() + 8
        while self.watching and time.monotonic() < deadline:
            time.sleep(.05)
        if ticket:
            try:
                guest.helper.token, guest.helper.timeout = ticket, 3
                guest.helper.request('POST', '/v1/room/leave')
            except FlowError:
                pass
        away = not own and (guest.route == 'away' or guest.link_node.running())
        guest.link_node.stop()
        guest.helper = guest.status = guest.ticket = None
        with self.lock:
            blocked = self.state.get('blocked')
            self.state = {**self._blank(message, error), 'blocked': blocked}
        if away and not self.service.updates_stop.is_set():
            self.service.start_link()

    def close(self):
        self.leave()
        if self.thread is not None:
            self.thread.join(timeout=6)
        if self.guest_ is not None:
            self.guest_.close()


class Room:
    """The friends on your own PS5, as a computer it trusts sees them and answers them."""

    def __init__(self, service):
        self.service = service
        self.people, self.available = [], None
        self.screen, self.code, self.code_failed, self.viewers = True, '', False, 0
        self.picture = None     # its quality, and how it comes now; None with a helper that has no choice of it
        self.wake = threading.Event()

    def snapshot(self):
        return {'available': self.available, 'people': [dict(p) for p in self.people],
                'screen': self.screen, 'code': self.code, 'code_failed': self.code_failed, 'viewers': self.viewers, 'picture': dict(self.picture) if self.picture else None}

    def together(self):
        """Whether friends are playing here now, and share the screen."""
        return self.available is True and self.screen and any(not p['waiting'] for p in self.people)

    def _helper(self):
        """A connection of its own, so answering a friend never waits for a stream."""
        with self.service.lock:
            helper, trusted = self.service.helper, self.service.status is not None
        if helper is None or not trusted:
            return None
        made = self.service.helper_factory(helper.host, helper.token)
        made.via, made.timeout = getattr(helper, 'via', None), 3
        return made

    def look(self):
        helper = self._helper()
        if helper is None:
            self.people, self.available, self.code = [], None, ''
            return
        try:
            room = helper.request('GET', '/v1/room')
            answer = room.get('people')
        except FlowError as failure:
            if failure.code == 'route':
                self.people, self.available = [], False     # an older helper
            return
        people = []
        for p in answer if isinstance(answer, list) else ():
            if not isinstance(p, dict) or type(p.get('id')) is not int or not isinstance(p.get('name'), str) or type(p.get('allowed')) is not int:
                continue
            people.append({'id': p['id'], 'name': ' '.join(p['name'].split())[:NAME], 'waiting': p.get('state') == 'waiting',
                           'here': p.get('here') is True, 'allowed': p['allowed'] & 7, 'watching': p.get('watching') is True,
                           'pad': p.get('pad') if p.get('pad') in ('live', 'failed') else 'making'})
        code = room.get('code')
        self.code = code if isinstance(code, str) and CODE.fullmatch(code) else ''
        self.code_failed, self.screen = room.get('code_failed') is True, room.get('screen') is not False
        self.viewers = room['viewers'] if type(room.get('viewers')) is int else 0
        self.people, self.available = people, True
        numbers = {key: room[key] for key in ('quality', 'kbps', 'height') if type(room.get(key)) is int}
        self.picture = dict(numbers, hevc=room.get('hevc') is True, live=room.get('picture') == 2) if len(numbers) == 3 and 0 <= numbers['quality'] < 4 else None

    def watch(self):
        while not self.service.updates_stop.is_set():
            try:
                self.look()
            except Exception:
                self.service.record('room', 'internal')
            self.wake.wait(1.5 if self._helper() is not None else .7)
            self.wake.clear()

    def act(self, action, values):
        if action == 'room':
            number, order = values.get('id'), values.get('do')
            if type(number) is not int or not isinstance(order, str) or not re.fullmatch(r'allow|remove|permit-[0-7]', order):
                raise FlowError('action', tr('Unknown action.'))
            threading.Thread(target=self._order, args=(number, order), daemon=True).start()
        elif action == 'room_quality':
            if values.get('quality') not in (0, 1, 2, 3):
                raise FlowError('action', tr('Unknown action.'))
            threading.Thread(target=self._post, args=(f"quality-{int(values['quality'])}",), daemon=True).start()
        elif action == 'room_screen':
            threading.Thread(target=self._post, args=(f"screen-{int(values.get('on') is True)}",), daemon=True).start()

    def _order(self, number, order):
        self._post(f'{number}/{order}')

    def _post(self, order):
        helper = self._helper()
        try:
            if helper is not None:
                helper.request('POST', '/v1/room/' + order)
        except FlowError as failure:
            self.service.record('room', 'failed', code=failure.code)
        self.wake.set()

