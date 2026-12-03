"""Read a bounded stream from the platform-specific capture process."""

import queue
import struct
import subprocess
import sys
import threading
from pathlib import Path
from typing import BinaryIO

import numpy as np
from numpy.typing import NDArray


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


class Capture:
    def __init__(self) -> None:
        self.audio: queue.Queue[NDArray[np.float32]] = queue.Queue(maxsize=32)
        self.events: queue.Queue[tuple[str, str | int]] = queue.Queue()
        self.process: subprocess.Popen[bytes] | None = None
        self.stopping = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if sys.platform != "darwin":
            raise RuntimeError("System audio capture currently requires macOS 14.2 or newer")
        helper = Path(__file__).resolve().parent.parent / "build/SpectrogramCapture.app/Contents/MacOS/spectrogram-capture"
        if not helper.is_file():
            raise RuntimeError("Capture helper is missing. Run 'make build' first.")
        self.process = subprocess.Popen([str(helper)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self) -> None:
        assert self.process is not None
        assert self.process.stdout is not None
        assert self.process.stderr is not None
        try:
            rate = read_header(self.process.stdout)
            self.events.put(("rate", rate))
            while not self.stopping.is_set():
                packet = read_packet(self.process.stdout)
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
