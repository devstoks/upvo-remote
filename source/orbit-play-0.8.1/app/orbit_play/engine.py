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
    from chiaki_py import HostRegistration, register_host, Session
    from chiaki_py.lib import Target
    if request["action"] == "register":
        registration = register(request, register_host, Target.PS5_1)
        sys.stdout.write(registration.model_dump_json())
        return
    if request["action"] != "stream":
        raise ValueError("Unknown engine action")
    # The player speaks the language the app is shown in.
    from .i18n import set_language
    set_language(request.get("language"))
    from .display import show_stream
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
        lambda incorrect: request_passcode(session.cp_session, bool(incorrect)))
    diagnostic = RegistrationDiagnostics()
    logger = logging.getLogger('chiaki_py.lib')
    handlers, level, propagate = logger.handlers[:], logger.level, logger.propagate
    disabled = logging.root.manager.disable
    logger.handlers[:] = [diagnostic]
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    logging.disable(logging.NOTSET)
    try:
        with session:
            print("ORBIT_PLAY_CONNECTED", flush=True)
            if friend is not None:
                result = play_on_friends(session, friend, show_stream, preferences, request.get('state_dir'))
            else:
                result = show_stream(session, preferences, request.get('state_dir'))
        if reasons:
            print("ORBIT_PLAY_QUIT:" + str(reasons[0]), flush=True)
            sys.exit(2)
        sys.exit(result)
    except SessionConnectError as error:
        print("ORBIT_PLAY_QUIT:" + str(int(error.reason)), flush=True)
        sys.exit(2)
    finally:
        if diagnostic.reason is not None:
            print('ORBIT_PLAY_STREAM_REASON:' + format(diagnostic.reason, '08x'), flush=True)
        logging.disable(disabled)
        logger.handlers[:], logger.level, logger.propagate = handlers, level, propagate
        # Keep the callback subscriptions alive until the session is closed.
        del subscription, passcode


def play_on_friends(session, friend, show_stream, preferences, state_dir):
    """A friend's PS5: the picture is the console's, and the inputs go to this person's own
    controller there. Being taken out of the PS5 closes the player."""
    from PyQt6.QtCore import QMetaObject, Qt
    from PyQt6.QtWidgets import QApplication
    from .friends import Channel, FriendSession

    def closed():
        app = QApplication.instance()
        if app is not None:
            QMetaObject.invokeMethod(app, 'quit', Qt.ConnectionType.QueuedConnection)
    channel = Channel(friend['address'], friend['port'], friend['ticket'], closed).start()
    try:
        return show_stream(FriendSession(session, channel), preferences, state_dir)
    finally:
        channel.stop()


_passcodes = None


def request_passcode(cp_session, incorrect):
    """Ask the parent for the profile's login passcode and answer the console with it."""
    global _passcodes
    print('ORBIT_PLAY_LOGIN_PIN:' + ('1' if incorrect else '0'), flush=True)
    if _passcodes is None:
        def read():
            for line in sys.stdin:
                match = re.fullmatch(r'LOGIN_PIN:([0-9]{4})', line.strip())
                if match:
                    cp_session.set_login_pin(match[1])
        _passcodes = threading.Thread(target=read, daemon=True)
        _passcodes.start()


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
