"""The player inside Upvo remote's own window.

The service runs a player as a process: it writes a request, reads lines, asks whether it ended and
ends it. This is the same thing on a thread, with the picture on the window's stage (stage.py)
instead of in a window of its own. engine.py and viewer.py do the work in both cases.
"""
import json
import queue
import subprocess
import threading

from PyQt6.QtCore import QObject, Qt, pyqtSignal

from .runtime import configure_engine

END = object()


class Closed(Exception):
    """The app's window is gone."""


class Hands(QObject):
    """Runs what other threads ask for on the window's thread."""
    _asked = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.closed = threading.Event()
        self._asked.connect(lambda job: job(), Qt.ConnectionType.QueuedConnection)

    def do(self, job):
        done, result = threading.Event(), {}

        def run():
            try:
                result['value'] = job()
            except BaseException as error:
                result['error'] = error
            done.set()
        if self.closed.is_set():
            raise Closed()
        self._asked.emit(run)
        while not done.wait(.1):
            if self.closed.is_set():
                raise Closed()
        if 'error' in result:
            raise result['error']
        return result.get('value')


class _Lines:
    """One end of a pipe, in memory."""

    def __init__(self):
        self.lines, self.closed = queue.Queue(), False

    def write(self, text):
        if self.closed:
            raise ValueError('closed')
        self.lines.put(text)

    def flush(self):
        pass

    def close(self):
        if not self.closed:
            self.closed = True
            self.lines.put(END)

    def __iter__(self):
        while (line := self.lines.get()) is not END:
            yield line
        self.lines.put(END)


class InnerPlayer:
    """What the service needs of subprocess.Popen, for a player on the window's stage."""

    def __init__(self, stage):
        configure_engine()      # before SDL is ever loaded here
        self.stage, self.stdin, self.stdout = stage, _Lines(), _Lines()
        self.returncode, self.session = None, None
        self.stopping, self.over = threading.Event(), threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if not self.over.wait(timeout):
            raise subprocess.TimeoutExpired('player', timeout)
        return self.returncode

    def terminate(self):
        self.stopping.set()
        session = self.session
        if session is not None:
            threading.Thread(target=session.disconnect, daemon=True).start()       # ends the wait for the console

    def kill(self):
        """Stop waiting for it: it goes away by itself once the console answers or gives up."""
        self._ended(1)

    def _ended(self, code):
        if self.returncode is None:
            self.returncode = code
        self.stdout.close()
        self.over.set()

    def say(self, line):
        if not self.stdout.closed:
            self.stdout.write(line + '\n')

    def _run(self):
        code = 1
        try:
            request = json.loads(next(iter(self.stdin)))
            code = self._watch(request) if request['action'] == 'watch' else self._stream(request)
        except Closed:
            code = 0
        except Exception:
            pass        # as when the player's process fails: the service says what happened
        finally:
            self._ended(code)

    def _until_over(self, over):
        while not (over.wait(.1) or self.stopping.is_set() or self.stage.hands.closed.is_set()):
            pass

    def _watch(self, request):
        over, why = threading.Event(), []

        def ended(reason):
            why.append(reason)
            over.set()
        viewer = self.stage.hands.do(lambda: self.stage.show_viewer(request, lambda: self.say('ORBIT_PLAY_CONNECTED'), ended))
        try:
            self._until_over(over)
        finally:
            self.stage.hands.do(lambda: self.stage.take_down(viewer))
        if why:
            self.say('UPVO_SCREEN:' + why[0])
            return 2
        return 0

    def _stream(self, request):
        from . import engine
        over = threading.Event()

        def show(session, preferences, state_dir):
            if self.stopping.is_set():
                return 0
            shown = self.stage.hands.do(lambda: self.stage.show_session(session, preferences, over.set))
            try:
                self._until_over(over)
            finally:
                self.stage.hands.do(lambda: self.stage.take_down(shown))
            return 0

        def opened(session):
            self.session = session
            if self.stopping.is_set():
                raise Closed()
        try:
            return engine.stream(request, self.say, show, engine.passcodes_from(self.stdin), over.set, opened)
        finally:
            self.session = None
