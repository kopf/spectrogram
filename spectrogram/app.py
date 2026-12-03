"""Qt interface for the live spectrogram."""

import queue
import sys
import time

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from .capture import Capture
from .processing import Settings, Spectrogram


PALETTES = {
    "Fire": ["#00000b", "#18004b", "#66007c", "#d00064", "#ff3000", "#ffff6a"],
    "Ice": ["#00000b", "#001047", "#00559a", "#00c5e0", "#eeffff"],
    "Grayscale": ["#000000", "#ffffff"],
}


class NoteAxis(pg.AxisItem):
    def tickValues(self, minVal: float, maxVal: float, size: float) -> list:
        c0 = np.log2(16.3515978313)
        first = int(np.ceil(minVal - c0))
        last = int(np.floor(maxVal - c0))
        return [(1, [c0 + octave for octave in range(first, last + 1)])]

    def tickStrings(self, values: list, scale: float, spacing: float) -> list[str]:
        c0 = np.log2(16.3515978313)
        return [f"C{round(value - c0)}" for value in values]


class Window(QtWidgets.QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("System Spectrogram")
        self.resize(1200, 620)
        self.capture: Capture | None = None
        self.analyzer: Spectrogram | None = None
        self.rate: int | None = None
        self.last_audio = 0.0
        self.failed = False

        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        layout = QtWidgets.QVBoxLayout(central)
        self.plot = pg.PlotWidget(axisItems={"left": NoteAxis(orientation="left")})
        self.plot.setBackground("#00000b")
        self.plot.setLabel("left", "Frequency")
        self.plot.setLabel("bottom", "Seconds before now")
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.hideButtons()
        self.image = pg.ImageItem(axisOrder="row-major")
        self.plot.addItem(self.image)
        layout.addWidget(self.plot, 1)

        controls = QtWidgets.QGridLayout()
        layout.addLayout(controls)
        self.history = self.combo(["5", "10", "25", "60"], "25")
        self.low = self.spin(10, 19000, 16.35, 2)
        self.high = self.spin(20, 192000, 17000, 0)
        self.floor = self.spin(-120, -1, -90, 0)
        self.ceiling = self.spin(-119, 12, 0, 0)
        self.resolution = self.combo(["Fast (8192)", "Balanced (16384)", "Detailed (32768)"], "Detailed (32768)")
        self.palette = self.combo(list(PALETTES), "Fire")
        for column, (label, widget) in enumerate([
            ("History (s)", self.history), ("Min Hz", self.low), ("Max Hz", self.high),
            ("Floor (dB)", self.floor), ("Ceiling (dB)", self.ceiling),
            ("Resolution", self.resolution), ("Palette", self.palette),
        ]):
            controls.addWidget(QtWidgets.QLabel(label), 0, column)
            controls.addWidget(widget, 1, column)
        self.pause = QtWidgets.QPushButton("Pause display")
        self.pause.setCheckable(True)
        controls.addWidget(self.pause, 1, 7)
        self.retry = QtWidgets.QPushButton("Restart capture")
        controls.addWidget(self.retry, 1, 8)
        self.status = QtWidgets.QLabel("Starting capture…")
        layout.addWidget(self.status)
        self.settings_error = QtWidgets.QLabel()
        layout.addWidget(self.settings_error)
        self.intensity_error = QtWidgets.QLabel()
        layout.addWidget(self.intensity_error)

        for widget in (self.history, self.resolution):
            widget.currentIndexChanged.connect(self.configure)
        for widget in (self.low, self.high):
            widget.editingFinished.connect(self.configure)
        for widget in (self.floor, self.ceiling):
            widget.editingFinished.connect(self.update_colors)
        self.palette.currentIndexChanged.connect(self.update_colors)
        self.pause.toggled.connect(self.toggle_pause)
        self.retry.clicked.connect(self.start_capture)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.update_audio)
        self.timer.start(33)
        self.update_colors()
        self.start_capture()

    @staticmethod
    def combo(items: list[str], selected: str) -> QtWidgets.QComboBox:
        widget = QtWidgets.QComboBox()
        widget.addItems(items)
        widget.setCurrentText(selected)
        return widget

    @staticmethod
    def spin(minimum: float, maximum: float, value: float, decimals: int) -> QtWidgets.QDoubleSpinBox:
        widget = QtWidgets.QDoubleSpinBox()
        widget.setRange(minimum, maximum)
        widget.setDecimals(decimals)
        widget.setValue(value)
        widget.setKeyboardTracking(False)
        return widget

    def start_capture(self) -> None:
        if self.capture:
            self.capture.stop()
        self.capture = Capture()
        self.rate = None
        self.analyzer = None
        self.last_audio = 0.0
        self.failed = False
        self.image.clear()
        self.status.setText("Starting system audio capture; allow access if macOS asks.")
        try:
            self.capture.start()
        except (OSError, RuntimeError) as error:
            self.failed = True
            self.status.setText(f"Capture failed: {error}")

    def configure(self) -> None:
        if self.rate is None:
            return
        try:
            fft_size = int(self.resolution.currentText().split("(")[1].rstrip(")"))
            settings = Settings(
                sample_rate=self.rate,
                fft_size=fft_size,
                hop_size=fft_size // 16,
                low_hz=self.low.value(),
                high_hz=self.high.value(),
                history_seconds=float(self.history.currentText()),
            )
        except ValueError as error:
            self.analyzer = None
            self.settings_error.setText(f"Invalid settings: {error}")
            return
        self.settings_error.clear()
        self.analyzer = Spectrogram(settings)
        self.image.setImage(self.analyzer.image(), autoLevels=False)
        y0, y1 = np.log2(settings.low_hz), np.log2(settings.high_hz)
        self.image.setRect(QtCore.QRectF(-settings.history_seconds, y0, settings.history_seconds, y1 - y0))
        self.plot.setRange(xRange=(-settings.history_seconds, 0), yRange=(y0, y1), padding=0)

    def update_colors(self) -> None:
        if self.floor.value() >= self.ceiling.value():
            self.intensity_error.setText("Invalid intensity: floor must be below ceiling.")
            return
        self.intensity_error.clear()
        colors = PALETTES[self.palette.currentText()]
        cmap = pg.ColorMap(np.linspace(0, 1, len(colors)), [pg.mkColor(color) for color in colors])
        self.image.setLookupTable(cmap.getLookupTable(nPts=256))
        self.image.setLevels((self.floor.value(), self.ceiling.value()))

    def toggle_pause(self, paused: bool) -> None:
        self.pause.setText("Resume display" if paused else "Pause display")
        if not paused:
            self.configure()

    def update_audio(self) -> None:
        if self.capture is None:
            return
        while True:
            try:
                kind, value = self.capture.events.get_nowait()
            except queue.Empty:
                break
            if kind == "rate":
                self.rate = int(value)
                self.configure()
                if self.analyzer is not None:
                    self.status.setText("Waiting for audio…")
            elif kind == "error":
                self.failed = True
                self.status.setText(f"Capture failed: {value}. Check System Settings → Privacy & Security → System Audio Recording, then restart capture.")
            elif kind == "device_changed":
                self.start_capture()
                return
        updated = False
        for _ in range(32):
            try:
                samples = self.capture.audio.get_nowait()
            except queue.Empty:
                break
            self.last_audio = time.monotonic()
            if not self.failed and self.analyzer is not None and not self.pause.isChecked():
                updated |= self.analyzer.feed(samples) > 0
                self.status.setText("Live — silence" if np.max(np.abs(samples)) < 1e-6 else "Live")
        if updated and self.analyzer is not None:
            self.image.setImage(self.analyzer.image(), autoLevels=False)
        if not self.failed and self.pause.isChecked():
            self.status.setText("Display paused; audio capture continues.")
        elif not self.failed and self.analyzer is not None and self.last_audio and time.monotonic() - self.last_audio > 3:
            self.status.setText("Waiting for audio; check the output device and capture permission.")

    def closeEvent(self, event: object) -> None:
        self.timer.stop()
        if self.capture is not None:
            self.capture.stop()
        super().closeEvent(event)


def main() -> None:
    app = QtWidgets.QApplication(sys.argv)
    window = Window()
    window.show()
    sys.exit(app.exec())
