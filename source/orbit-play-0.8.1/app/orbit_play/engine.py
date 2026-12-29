"""Isolated native engine workers. No PSN login, web authorization, or discovery."""
import json
import logging
import re
import sys
import threading

from .runtime import configure_engine


class RegistrationFailed(Exception):
    """Native registration failed; its exception text can contain credentials."""


class RegistrationDiagnostics(logging.Handler):
    """Extract two numeric protocol fields and discard every other log message."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.http_status = self.reason = None

    def emit(self, record):
        message = record.getMessage()
        status = re.fullmatch(r'Regist received HTTP code ([1-5][0-9]{2})', message)
        reason = re.fullmatch(r'Reported Application Reason: (0x[0-9a-fA-F]{1,8}) \([^\r\n]*\)', message)
        if status:
            self.http_status = int(status[1])
        if reason:
            self.reason = int(reason[1], 16)


def register(request, register_host, target):
    diagnostic = RegistrationDiagnostics()
    logger = logging.getLogger('chiaki_py.lib')
    handlers, level, propagate = logger.handlers[:], logger.level, logger.propagate
    disabled = logging.root.manager.disable
    logger.handlers[:] = [diagnostic]
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    logging.disable(logging.NOTSET)
    try:
        return register_host(host=request['host'], psn_id=request['account_id'],
                             pin=request['pin'], target=target, broadcast=False)
    except RuntimeError:
        if diagnostic.http_status is not None:
            print('ORBIT_PLAY_REGISTRATION_HTTP:' + str(diagnostic.http_status), file=sys.stderr)
        if diagnostic.reason is not None:
            print('ORBIT_PLAY_REGISTRATION_REASON:' + format(diagnostic.reason, '08x'), file=sys.stderr)
        raise RegistrationFailed() from None
    finally:
        logging.disable(disabled)
        logger.handlers[:], logger.level, logger.propagate = handlers, level, propagate


def main():
    configure_engine()
    # Native debug output may include registration material; never send it to UI logs.
    logging.disable(logging.CRITICAL)
    # One request line; during a stream the parent may then send a login passcode.
    request = json.loads(sys.stdin.readline())
    if request["action"] == "watch":
        # A friend's PS5 passing its screen on: no engine, no pairing.
        from .i18n import set_language
        from .screen import watch
        set_language(request.get("language"))
        sys.exit(watch(request))
    if request["action"] == "self-test":
        # Never open a session or enumerate controllers/audio devices in this probe.
        try:
            from importlib.metadata import version
            engine_version = version('chiaki-py')
            if engine_version != '0.3.3+orbitplay.3':
                raise RuntimeError('The patched native engine is missing; run make setup.')
            from chiaki_py.gui import StreamDisplay
            from dualsense_py.backends import SDL3Backend
            import miniaudio
            import av
            for codec in ("h264", "opus"):
                av.CodecContext.create(codec, "r")
            import sdl3
            from .settings import native, defaults
            settings = native(defaults())
            assert settings.get_bitrate_local_ps5() == defaults()["bitrate"]
            print(json.dumps({"engine": "ok", "engine_version": engine_version,
                              "sdl_version": sdl3.SDL_GetVersion()}))
        except Exception:
            # Import diagnostics are safe here: this action contains no credentials.
            import traceback
            traceback.print_exc()
            sys.exit(1)
        return
    if request["action"] == "register":
        from chiaki_py import register_host
        from chiaki_py.lib import Target
        registration = register(request, register_host, Target.PS5_1)
        sys.stdout.write(registration.model_dump_json())
        return
    if request["action"] != "stream":
        raise ValueError("Unknown engine action")
    # The player speaks the language the app is shown in.
    from .i18n import set_language
    set_language(request.get("language"))
    from .display import show_stream

    def closed():
        from PyQt6.QtCore import QMetaObject, Qt
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            QMetaObject.invokeMethod(app, 'quit', Qt.ConnectionType.QueuedConnection)
    sys.exit(stream(request, lambda line: print(line, flush=True), show_stream, passcodes_from(sys.stdin), closed))


def stream(request, say, show, listen, closed, opened=lambda session: None):
    """A stream from start to end: returns the exit code. `say` takes the lines the app reads,
    `show` shows the session until it is over, `listen` waits for a login passcode."""
    from chiaki_py import HostRegistration, Session
    friend = request.get("friend")
    registration = HostRegistration.model_validate(request["registration"])
    # The parent enforces a connection deadline. The marker contains no secrets.
    from .settings import native, validate
    from chiaki_py.session import SessionConnectError
    preferences = validate(request.get("settings", {}))
    session = Session(registration, settings=native(preferences), keyboard=preferences['keyboard'])
    reasons = []
    def ended(reason):
        if int(reason) > 1:
            reasons.append(int(reason))
    subscription = session.cp_session.on_session_quit().subscribe(ended)
    passcode = session.cp_session.on_login_pin_requested().subscribe(
        lambda incorrect: (say('ORBIT_PLAY_LOGIN_PIN:' + ('1' if incorrect else '0')), listen(session.cp_session)))
    diagnostic = RegistrationDiagnostics()
    logger = logging.getLogger('chiaki_py.lib')
    handlers, level, propagate = logger.handlers[:], logger.level, logger.propagate
    disabled = logging.root.manager.disable
    logger.handlers[:] = [diagnostic]
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    logging.disable(logging.NOTSET)
    try:
        opened(session)
        with session:
            say("ORBIT_PLAY_CONNECTED")
            if friend is not None:
                result = play_on_friends(session, friend, show, preferences, request.get('state_dir'), closed)
            else:
                result = show(session, preferences, request.get('state_dir'))
        if reasons:
            say("ORBIT_PLAY_QUIT:" + str(reasons[0]))
            return 2
        return result or 0
    except SessionConnectError as error:
        say("ORBIT_PLAY_QUIT:" + str(int(error.reason)))
        return 2
    finally:
        if diagnostic.reason is not None:
            say('ORBIT_PLAY_STREAM_REASON:' + format(diagnostic.reason, '08x'))
        logging.disable(disabled)
        logger.handlers[:], logger.level, logger.propagate = handlers, level, propagate
        # Keep the callback subscriptions alive until the session is closed.
        del subscription, passcode


def play_on_friends(session, friend, show, preferences, state_dir, closed):
    """A friend's PS5: the picture is the console's, and the inputs go to this person's own
    controller there. Being taken out of the PS5 closes the player."""
    from .friends import Channel, FriendSession
    channel = Channel(friend['address'], friend['port'], friend['ticket'], closed).start()
    try:
        return show(FriendSession(session, channel), preferences, state_dir)
    finally:
        channel.stop()


def passcodes_from(source):
    """Waits, once, for the login passcode the parent sends on this stream, and answers the console with it."""
    waiting = []

    def listen(cp_session):
        if waiting:
            return

        def read():
            for line in source:
                match = re.fullmatch(r'LOGIN_PIN:([0-9]{4})', line.strip())
                if match:
                    cp_session.set_login_pin(match[1])
        waiting.append(threading.Thread(target=read, daemon=True))
        waiting[0].start()
    return listen


def run():
    try:
        main()
    except RegistrationFailed:
        print("ORBIT_PLAY_REGISTRATION_FAILED", file=sys.stderr)
        sys.exit(1)
    except Exception:
        # Pairing keys and raw engine errors are intentionally not printed.
        print("ORBIT_PLAY_ENGINE_ERROR", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    run()
