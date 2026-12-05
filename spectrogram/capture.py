"""Read a bounded stream from the platform-specific capture process."""

import queue
import shutil
import struct
import subprocess
import sys
import threading
from pathlib import Path
from typing import BinaryIO

import numpy as np
from numpy.typing import NDArray

LINUX_SAMPLE_RATE = 48000
LINUX_PACKET_BYTES = 4096
MACOS_HELPER = Path(__file__).resolve().parent.parent / "build/SpectrogramCapture.app/Contents/MacOS/spectrogram-capture"


def read_exact(stream: BinaryIO, size: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        chunk = stream.read(size - len(chunks))
        if not chunk:
            raise EOFError("Audio capture ended unexpectedly")
        chunks.extend(chunk)
    return bytes(chunks)


def read_header(stream: BinaryIO) -> int:
    line = stream.readline(128)
    parts = line.decode("ascii").strip().split()
    if len(parts) != 4 or parts[:2] != ["SPECTROGRAM", "1"] or parts[3] != "2":
        raise ValueError(f"Invalid capture header: {line!r}")
    sample_rate = int(parts[2])
    if not 8000 <= sample_rate <= 384000:
        raise ValueError(f"Unsupported sample rate: {sample_rate}")
    return sample_rate


def read_packet(stream: BinaryIO) -> NDArray[np.float32]:
    size = struct.unpack("<I", read_exact(stream, 4))[0]
    if not 0 < size <= 1024 * 1024 or size % 8:
        raise ValueError(f"Invalid audio packet size: {size}")
    return np.frombuffer(read_exact(stream, size), dtype="<f4").reshape(-1, 2)


def read_pcm_packet(stream: BinaryIO) -> NDArray[np.float32]:
    return np.frombuffer(read_exact(stream, LINUX_PACKET_BYTES), dtype="<f4").reshape(-1, 2)


def check_linux_requirements() -> None:
    missing = [command for command in ("pactl", "parec") if shutil.which(command) is None]
    if missing:
        raise RuntimeError(
            f"Linux audio capture requires 'pactl' and 'parec' (provided by pulseaudio-utils). "
            f"Missing from PATH: {', '.join(missing)}."
        )


def check_requirements() -> None:
    if sys.platform == "darwin":
        if not MACOS_HELPER.is_file():
            raise RuntimeError("Capture helper is missing. Run 'make build' first.")
    elif sys.platform.startswith("linux"):
        check_linux_requirements()
    else:
        raise RuntimeError("System audio capture is supported on macOS and Linux.")


def linux_monitor_source() -> str:
    check_linux_requirements()
    try:
        result = subprocess.run(
            ["pactl", "get-default-sink"], check=True, capture_output=True, text=True,
        )
    except subprocess.CalledProcessError as error:
        detail = error.stderr.strip()
        raise RuntimeError(f"Unable to detect the default audio output with pactl: {detail or error}") from error
    sink = result.stdout.strip()
    if not sink:
        raise RuntimeError("No default audio output is configured.")
    return f"{sink}.monitor"


class Capture:
    def __init__(self) -> None:
        self.audio: queue.Queue[NDArray[np.float32]] = queue.Queue(maxsize=32)
        self.events: queue.Queue[tuple[str, str | int]] = queue.Queue()
        self.process: subprocess.Popen[bytes] | None = None
        self.stopping = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if sys.platform == "darwin":
            check_requirements()
            command = [str(MACOS_HELPER)]
        elif sys.platform.startswith("linux"):
            source = linux_monitor_source()
            command = [
                "parec", f"--device={source}", "--format=float32le", f"--rate={LINUX_SAMPLE_RATE}",
                "--channels=2", "--raw",
            ]
        else:
            raise RuntimeError("System audio capture is supported on macOS and Linux.")
        self.process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self) -> None:
        assert self.process is not None
        assert self.process.stdout is not None
        assert self.process.stderr is not None
        try:
            if sys.platform.startswith("linux"):
                rate = LINUX_SAMPLE_RATE
            else:
                rate = read_header(self.process.stdout)
            self.events.put(("rate", rate))
            while not self.stopping.is_set():
                packet = read_pcm_packet(self.process.stdout) if sys.platform.startswith("linux") else read_packet(self.process.stdout)
                try:
                    self.audio.put_nowait(packet)
                except queue.Full:
                    raise RuntimeError("Audio processing fell behind; restart capture.") from None
        except (EOFError, ValueError, UnicodeError, OSError, RuntimeError) as error:
            if not self.stopping.is_set():
                if self.process.poll() is None:
                    self.process.terminate()
                try:
                    _, stderr = self.process.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    _, stderr = self.process.communicate()
                detail = stderr.decode("utf-8", errors="replace").strip()
                if "Default output device changed; restarting capture." in detail:
                    self.events.put(("device_changed", detail))
                else:
                    self.events.put(("error", detail or str(error)))

    def stop(self) -> None:
        self.stopping.set()
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
        if self.thread is not None:
            self.thread.join(timeout=3)
        if self.process is not None:
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
