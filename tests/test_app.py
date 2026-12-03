import os
import queue

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from spectrogram import app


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
