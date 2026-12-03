"""Streaming spectral analysis independent of the GUI and capture backend."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class Settings:
    sample_rate: int
    fft_size: int = 32768
    hop_size: int = 2048
    low_hz: float = 16.35
    high_hz: float = 17000
    rows: int = 512
    history_seconds: float = 25

    def __post_init__(self) -> None:
        if self.sample_rate <= 0 or self.fft_size < 2 or not 0 < self.hop_size <= self.fft_size:
            raise ValueError("Invalid sample rate, FFT size or hop size")
        if not 0 < self.low_hz < self.high_hz <= self.sample_rate / 2:
            raise ValueError("Frequency range must lie within the Nyquist frequency")
        if self.rows < 2 or self.history_seconds <= 0:
            raise ValueError("History and number of rows must be positive")


class Spectrogram:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.frequencies = np.geomspace(settings.low_hz, settings.high_hz, settings.rows)
        self.window = np.hanning(settings.fft_size)
        self.bins = np.fft.rfftfreq(settings.fft_size, 1 / settings.sample_rate)
        ratio = (settings.high_hz / settings.low_hz) ** (1 / (settings.rows - 1))
        edges = np.concatenate((self.frequencies / np.sqrt(ratio), [self.frequencies[-1] * np.sqrt(ratio)]))
        self.bin_rows = np.searchsorted(edges, self.bins, side="right") - 1
        self.in_range = (self.bin_rows >= 0) & (self.bin_rows < settings.rows)
        self.samples = np.empty((0, 2), dtype=np.float32)
        self.capacity = max(1, int(np.ceil(settings.history_seconds * settings.sample_rate / settings.hop_size)))
        self.history = np.full((settings.rows, self.capacity), -120, dtype=np.float32)
        self.columns = 0
        self.write_index = 0

    def feed(self, samples: NDArray[np.float32]) -> int:
        if samples.ndim != 2 or samples.shape[1] != 2:
            raise ValueError("Expected stereo samples with shape (frames, 2)")
        self.samples = np.concatenate((self.samples, samples))
        count = 0
        while len(self.samples) >= self.settings.fft_size:
            block = self.samples[: self.settings.fft_size] * self.window[:, None]
            spectrum = np.fft.rfft(block, axis=0)
            magnitude = np.sqrt(np.mean(np.abs(spectrum) ** 2, axis=1))
            magnitude *= 2 / self.window.sum()
            rows = np.zeros(self.settings.rows)
            np.maximum.at(rows, self.bin_rows[self.in_range], magnitude[self.in_range])
            empty = rows == 0
            rows[empty] = np.interp(self.frequencies[empty], self.bins, magnitude)
            self.history[:, self.write_index] = 20 * np.log10(np.maximum(rows, 1e-6))
            self.write_index = (self.write_index + 1) % self.capacity
            self.columns = min(self.columns + 1, self.capacity)
            self.samples = self.samples[self.settings.hop_size :]
            count += 1
        return count

    def image(self) -> NDArray[np.float32]:
        return np.roll(self.history, -self.write_index, axis=1)


def note_name(hz: float) -> str:
    midi = round(69 + 12 * np.log2(hz / 440))
    names = ("C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B")
    return f"{names[midi % 12]}{midi // 12 - 1}"
