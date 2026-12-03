import io
import struct

import numpy as np
import pytest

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
