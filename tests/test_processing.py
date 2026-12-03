import numpy as np
import pytest

from spectrogram.processing import Settings, Spectrogram, note_name


def test_stereo_tone_maps_to_expected_log_frequency_even_in_antiphase():
    rate = 48000
    settings = Settings(sample_rate=rate, fft_size=32768, hop_size=2048)
    spectrogram = Spectrogram(settings)
    tone = np.sin(2 * np.pi * 440 * np.arange(settings.fft_size) / rate).astype(np.float32)
    assert spectrogram.feed(np.column_stack((tone, -tone))) == 1
    image = spectrogram.image()
    peak = spectrogram.frequencies[np.argmax(image[:, -1])]
    assert peak == pytest.approx(440, rel=0.015)
    assert image[:, -1].max() > -6
    assert note_name(peak) == "A4"


def test_silence_is_finite_and_rolling_history_is_bounded():
    settings = Settings(sample_rate=8000, fft_size=1024, hop_size=512,
                        low_hz=20, high_hz=3000, rows=32, history_seconds=0.1)
    spectrogram = Spectrogram(settings)
    spectrogram.feed(np.zeros((5000, 2), dtype=np.float32))
    assert spectrogram.columns == spectrogram.capacity == 2
    assert spectrogram.image().shape == (32, 2)
    assert np.isfinite(spectrogram.image()).all()
    assert np.all(spectrogram.image() == -120)
    assert len(spectrogram.samples) < settings.fft_size


def test_input_validation():
    with pytest.raises(ValueError):
        Settings(sample_rate=48000, high_hz=25000)
    with pytest.raises(ValueError):
        Spectrogram(Settings(sample_rate=48000)).feed(np.zeros(10, dtype=np.float32))
