import argparse
import sys
import threading

from .service import Service
from .storage import Store


def main():
    if sys.argv[1:2] == ["control"]:
        from .control import main as control
        sys.exit(control(sys.argv[2:], prog="python -m orbit_play control"))
    if sys.argv[1:] == ["--engine"]:
        from .engine import run
        run()
        return
    if sys.argv[1:] == ["--self-test"]:
        from .selftest import run
        run()
        return
    if sys.argv[1:] == ["--controller-check"]:
        from .controller_check import run
        run()
        return
    parser = argparse.ArgumentParser(description="Upvo remote: play your PS5 on this computer")
    parser.add_argument("--state-dir")
    parser.add_argument("--play", nargs="?", const="", metavar="PS5",
                        help="Go straight into a stream from a saved PS5, by its name or address (the last one used "
                             "when none is given), and quit when the stream ends")
    parser.add_argument("--game", metavar="TITLE_ID", help="With --play: start in this game instead of the saved choice")
    parser.add_argument("--power-off", action="store_true", help="With --play: turn the PS5 off when the stream ends")
    args = parser.parse_args()
    if args.play is None and (args.game or args.power_off):
        parser.error("--game and --power-off go with --play")
    from PyQt6.QtCore import QLocale, QMetaObject, Qt
    from PyQt6.QtWidgets import QApplication
    from .storage import copy_name
    from .window import MainWindow
    service = Service(Store(args.state_dir))

    def unexpected(kind, error, trace):
        # Without this, Qt ends the whole app for a mistake in one of its handlers.
        service.record('window', 'internal')
        sys.__excepthook__(kind, error, trace)
    sys.excepthook = unexpected
    app = QApplication(["Upvo remote"])
    app.setApplicationName("Upvo remote")
    # The same look on every system: the sheet in widgets.py draws over one plain style.
    app.setStyle("Fusion")
    # A dark title bar on macOS and Windows, to go with the window.
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    service.follow_system(list(QLocale.system().uiLanguages()))
    # At most daily, and only while "Check for updates" is on.
    threading.Thread(target=service.watch_updates, daemon=True).start()
    threading.Thread(target=service.start_link, daemon=True).start()
    threading.Thread(target=service.watch_local, daemon=True).start()
    threading.Thread(target=service.room.watch, daemon=True).start()
    # An installed update restarts the app: quit from the service's thread.
    service.quit_app = lambda: QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)
    try:
        window = MainWindow(service, copy_name(args.state_dir))
        window.show()
        if args.play is not None:
            # The window shows the connection being made, and stays if something needs the user.
            service.after_shortcut = service.quit_app
            service.start("shortcut", {"console": args.play, "game": args.game or "", "power_off": args.power_off})
        app.exec()
    except KeyboardInterrupt:
        pass
    finally:
        service.close()


if __name__ == "__main__":
    main()
