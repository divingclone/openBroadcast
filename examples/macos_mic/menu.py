"""Opt-in menu bar controller. No launch agents or persistent preferences."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QTimer, QLockFile, QStandardPaths
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon, QStyle

HERE = Path(__file__).resolve().parent


def audio(*args):
    result = subprocess.run(
        [HERE / "audioctl", *args], capture_output=True, text=True, timeout=6
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Core Audio command failed")
    return result.stdout.strip()


class Menu:
    def __init__(self, app, args):
        self.args = args
        self.previous = None
        self.managed = False
        self.app = app
        self.tray = QSystemTrayIcon()
        self.menu = QMenu()
        self.menu.addAction(args.input).setEnabled(False)
        self.start_actions = []
        for label, mode in [
            ("CPU", "cpu"),
            ("Metal (MLX)", "metal"),
            ("Core ML", "coreml"),
        ]:
            action = self.menu.addAction("Start · " + label)
            action.triggered.connect(lambda checked=False, m=mode: self.start(m))
            self.start_actions.append(action)
        self.stop_action = self.menu.addAction("Stop")
        self.stop_action.triggered.connect(self.stop)
        self.menu.addSeparator()
        self.menu.addAction("Quit", app.quit)
        self.tray.setContextMenu(self.menu)
        self.worker = QProcess()
        self.worker.setProcessChannelMode(QProcess.ForwardedErrorChannel)
        self.worker.readyReadStandardOutput.connect(self.read)
        self.worker.finished.connect(self.finished)
        self.timer = QTimer(singleShot=True, interval=20000)
        self.timer.timeout.connect(lambda: self.stop("Microphone startup timed out"))
        app.aboutToQuit.connect(self.stop)
        self.update(False)
        self.tray.show()

    def update(self, active):
        for action in self.start_actions:
            action.setEnabled(not active)
        self.stop_action.setEnabled(active)
        icon = QStyle.SP_MediaPlay if active else QStyle.SP_MediaStop
        self.tray.setIcon(self.app.style().standardIcon(icon))
        self.tray.setToolTip("OpenBroadcast · " + (self.mode if active else "Off"))

    def start(self, mode):
        self.mode = mode
        self.stopping = False
        self.update(True)
        try:
            if self.args.default_input:
                self.previous = audio("save")
            if self.args.manage_blackhole:
                audio("show")
                self.managed = True
            self.worker.start(
                sys.executable, [str(HERE / "route.py"), mode, self.args.input]
            )
            if not self.worker.waitForStarted(3000):
                raise RuntimeError(self.worker.errorString())
            self.timer.start()
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            self.stop(str(exc))

    def read(self):
        while self.worker.canReadLine():
            line = bytes(self.worker.readLine()).decode().strip()
            if line != "READY":
                print(line, flush=True)
            elif not self.stopping:
                self.timer.stop()
                if self.previous:
                    try:
                        audio("select", self.previous)
                    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                        self.stop(str(exc))

    def finished(self, *_):
        if not self.stopping:
            self.stop("Audio worker stopped. Check the terminal for details.")

    def stop(self, error=None):
        if not self.stop_action.isEnabled():
            return
        self.stopping = True
        self.timer.stop()
        if self.worker.state() != QProcess.NotRunning:
            self.worker.closeWriteChannel()
        if (
            self.worker.state() != QProcess.NotRunning
            and not self.worker.waitForFinished(3000)
        ):
            self.worker.kill()
            self.worker.waitForFinished(1000)
        try:
            if self.previous:
                audio("restore", self.previous)
            if self.managed:
                audio("hide")
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            error = str(exc)
        self.managed = False
        self.previous = None
        self.update(False)
        if error:
            QMessageBox.warning(None, "OpenBroadcast", str(error))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--default-input", action="store_true")
    parser.add_argument("--manage-blackhole", action="store_true")
    args = parser.parse_args()
    if args.input == "BlackHole 2ch":
        parser.error("Choose a physical input to avoid a feedback loop")
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    lock = QLockFile(
        QStandardPaths.writableLocation(QStandardPaths.TempLocation)
        + "/openbroadcast-mic-"
        + str(os.getuid())
        + ".lock"
    )
    lock.setStaleLockTime(0)
    if not lock.tryLock():
        sys.exit("Microphone menu already running")
    menu = Menu(app, args)
    sys.exit(app.exec())
