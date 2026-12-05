import os
import queue

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from spectrogram import app, capture


class FakeCapture:
    def __init__(self):
        self.audio = queue.Queue()
        self.events = queue.Queue()
        self.stopped = False

    def start(self):
        pass

    def stop(self):
        self.stopped = True


@pytest.fixture
def window(monkeypatch):
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setattr(app, "Capture", FakeCapture)
    widget = app.Window()
    yield widget
    widget.close()
    application.processEvents()


def test_controls_process_audio_and_pause(window):
    window.capture.events.put(("rate", 48000))
    window.update_audio()
    tone = np.sin(2 * np.pi * 440 * np.arange(32768) / 48000).astype(np.float32)
    window.capture.audio.put(np.column_stack((tone, tone)))
    window.update_audio()
    assert window.analyzer.columns == 1
    assert window.status.text() == "Live"
    assert window.image.image is not None
    bounds = window.image.mapRectToParent(window.image.boundingRect())
    assert bounds.left() == pytest.approx(-25)
    assert bounds.right() == pytest.approx(0)
    assert bounds.top() == pytest.approx(np.log2(16.35))
    assert bounds.bottom() == pytest.approx(np.log2(17000))
    window.pause.setChecked(True)
    window.capture.audio.put(np.zeros((32768, 2), dtype=np.float32))
    window.update_audio()
    assert window.analyzer.columns == 1
    assert "paused" in window.status.text()
    window.pause.setChecked(False)
    assert window.analyzer.columns == 0
    window.history.setCurrentText("10")
    assert window.analyzer.settings.history_seconds == 10
    window.palette.setCurrentText("Ice")
    assert window.image.lut is not None


def test_invalid_settings_and_device_change(window):
    window.capture.events.put(("rate", 48000))
    window.update_audio()
    window.low.setValue(18000)
    window.configure()
    assert window.analyzer is None
    assert "Invalid settings" in window.settings_error.text()
    previous = window.capture
    previous.events.put(("device_changed", "output changed"))
    window.update_audio()
    assert previous.stopped
    assert window.capture is not previous


def test_command_line_settings_are_applied(monkeypatch):
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setattr(app, "Capture", FakeCapture)
    options = app.parse_args([
        "--history", "10", "--min-hz", "30.5", "--max-hz", "12000",
        "--floor-db", "-80", "--ceiling-db", "-5", "--resolution", "fast",
        "--palette", "ice", "--paused",
    ])
    window = app.Window(options)
    try:
        window.capture.events.put(("rate", 48000))
        window.update_audio()
        settings = window.analyzer.settings
        assert (settings.history_seconds, settings.low_hz, settings.high_hz) == (10, 30.5, 12000)
        assert settings.fft_size == 8192
        assert window.floor.value() == -80
        assert window.ceiling.value() == -5
        assert window.palette.currentText() == "Ice"
        assert window.pause.isChecked()
        assert window.pause.text() == "Resume display"
        window.capture.audio.put(np.ones((8192, 2), dtype=np.float32))
        window.update_audio()
        assert window.analyzer.columns == 0
    finally:
        window.close()
        application.processEvents()


@pytest.mark.parametrize(("controls", "axes"), [(True, True), (True, False), (False, True), (False, False)])
def test_visibility_options(monkeypatch, controls, axes):
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setattr(app, "Capture", FakeCapture)
    options = app.parse_args([
        "--controls" if controls else "--no-controls",
        "--axes" if axes else "--no-axes",
    ])
    window = app.Window(options)
    window.show()
    application.processEvents()
    try:
        assert window.history.isVisible() == controls
        assert window.status.isVisible() == controls
        assert window.plot.getAxis("left").isVisible() == axes
        assert window.plot.getAxis("bottom").isVisible() == axes
        if not controls and not axes:
            assert window.centralWidget().layout().contentsMargins().left() == 0
    finally:
        window.close()
        application.processEvents()


def test_hidden_controls_still_report_capture_and_settings_errors(monkeypatch):
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setattr(app, "Capture", FakeCapture)
    window = app.Window(app.parse_args(["--no-controls"]))
    try:
        window.capture.events.put(("rate", 22050))
        window.update_audio()
        assert "Invalid settings" in window.error_dialog.text()
        window.error_dialog.close()
        window.capture.events.put(("error", "capture unavailable"))
        window.update_audio()
        assert "capture unavailable" in window.error_dialog.text()
    finally:
        window.close()
        application.processEvents()


@pytest.mark.parametrize("missing", [("pactl",), ("parec",), ("pactl", "parec")])
def test_missing_linux_requirements_exit_before_creating_window(monkeypatch, missing):
    monkeypatch.setattr(capture.sys, "platform", "linux")
    monkeypatch.setattr(capture.shutil, "which", lambda command: None if command in missing else f"/usr/bin/{command}")
    monkeypatch.setattr(app.sys, "argv", ["spectrogram"])
    monkeypatch.setattr(app.QtWidgets, "QApplication", lambda *args: pytest.fail("GUI must not start"))

    with pytest.raises(SystemExit) as exc:
        app.main()
    message = str(exc.value.code)
    assert all(command in message for command in missing)
    assert "pulseaudio-utils" in message


def test_missing_macos_helper_exits_before_creating_window(monkeypatch):
    monkeypatch.setattr(capture.sys, "platform", "darwin")
    monkeypatch.setattr(capture.Path, "is_file", lambda self: False)
    monkeypatch.setattr(app.sys, "argv", ["spectrogram"])
    monkeypatch.setattr(app.QtWidgets, "QApplication", lambda *args: pytest.fail("GUI must not start"))

    with pytest.raises(SystemExit, match="make build"):
        app.main()


@pytest.mark.parametrize("arguments", [
    ["--history", "12"], ["--min-hz", "nan"], ["--min-hz", "10.123"],
    ["--min-hz", "100", "--max-hz", "100"], ["--floor-db", "-1", "--ceiling-db", "-2"],
    ["--palette", "unknown"], ["--resolution", "unknown"],
])
def test_invalid_command_line_settings_are_rejected(arguments):
    with pytest.raises(SystemExit) as exc:
        app.parse_args(arguments)
    assert exc.value.code == 2
