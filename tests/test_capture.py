import io
import struct

import numpy as np
import pytest

from spectrogram import capture
from spectrogram.capture import read_header, read_packet


class PartialReader(io.BytesIO):
    def read(self, size=-1):
        return super().read(min(size, 3))


def test_audio_framing_handles_short_reads():
    audio = np.array([[0.5, -0.5], [0.25, 0.75]], dtype="<f4")
    stream = PartialReader(b"SPECTROGRAM 1 48000 2\n" + struct.pack("<I", audio.nbytes) + audio.tobytes())
    assert read_header(stream) == 48000
    np.testing.assert_array_equal(read_packet(stream), audio)


@pytest.mark.parametrize("data", [
    b"invalid\n",
    b"SPECTROGRAM 1 0 2\n",
    b"SPECTROGRAM 1 48000 1\n",
])
def test_rejects_bad_headers(data):
    with pytest.raises(ValueError):
        read_header(io.BytesIO(data))


def test_rejects_bad_or_incomplete_packets():
    with pytest.raises(ValueError):
        read_packet(io.BytesIO(struct.pack("<I", 7)))
    with pytest.raises(EOFError):
        read_packet(io.BytesIO(struct.pack("<I", 8) + b"1234"))


def test_linux_pcm_packet_reads_stereo_float_samples():
    audio = np.zeros((capture.LINUX_PACKET_BYTES // 8, 2), dtype="<f4")
    audio[0] = (0.5, -0.5)
    np.testing.assert_array_equal(capture.read_pcm_packet(io.BytesIO(audio.tobytes())), audio)


def test_linux_monitor_source_uses_default_output_monitor(monkeypatch):
    class Result:
        stdout = "alsa_output.pci-0000_00_1f.3.analog-stereo\n"

    commands = []
    monkeypatch.setattr(capture.shutil, "which", lambda command: f"/usr/bin/{command}")
    monkeypatch.setattr(capture.subprocess, "run", lambda command, **kwargs: commands.append(command) or Result())

    assert capture.linux_monitor_source() == "alsa_output.pci-0000_00_1f.3.analog-stereo.monitor"
    assert commands == [["pactl", "get-default-sink"]]


def test_linux_monitor_source_reports_missing_audio_tools(monkeypatch):
    monkeypatch.setattr(capture.shutil, "which", lambda command: None if command == "parec" else "/usr/bin/pactl")
    with pytest.raises(RuntimeError, match="pactl.*parec"):
        capture.linux_monitor_source()


def test_linux_capture_starts_parec_on_default_monitor(monkeypatch):
    class Result:
        stdout = "default_output\n"

    class Process:
        stdout = None
        stderr = None

    class Thread:
        def __init__(self, **kwargs):
            pass

        def start(self):
            pass

    commands = []
    monkeypatch.setattr(capture.sys, "platform", "linux")
    monkeypatch.setattr(capture.shutil, "which", lambda command: f"/usr/bin/{command}")
    monkeypatch.setattr(capture.subprocess, "run", lambda *args, **kwargs: Result())
    monkeypatch.setattr(capture.subprocess, "Popen", lambda command, **kwargs: commands.append(command) or Process())
    monkeypatch.setattr(capture.threading, "Thread", Thread)

    instance = capture.Capture()
    instance.start()

    assert commands == [[
        "parec", "--device=default_output.monitor", "--format=float32le", "--rate=48000",
        "--channels=2", "--raw",
    ]]
