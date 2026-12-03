# System Spectrogram

A live, scrolling spectrogram of system audio, inspired by the foobar2000 visualizer.
The first version supports macOS 14.2 or newer. Audio stays on the computer; the app
does not record, export, or transmit it.

## Requirements and running

- macOS 14.2+, with the Xcode command-line tools (`xcode-select --install`).
- [uv](https://docs.astral.sh/uv/) for the Python environment.

From the project directory:

```sh
uv sync --extra dev
make run
```

`make run` builds a small Swift Core Audio helper in a locally signed app bundle
and starts the Python UI. The bundle provides the identity and usage description
needed for macOS system-audio permission; it is not a distributable signed app.
The first time capture starts, allow system audio recording when prompted. No
virtual audio driver is required, and playback is not muted.

To run tests, use `make test`. To start without rebuilding, use `uv run spectrogram`
after `make build`.

## Display and controls

Time runs from left to right, with the most recent audio at the right edge.
Frequency is logarithmic, with C-note octave markers; colors represent level,
not pitch. The controls set visible history, minimum and maximum frequencies,
the displayed dB range, FFT resolution, and palette. Confirm edited numeric
values with Enter or by leaving the field. The minimum must be below the maximum,
and the maximum cannot exceed half the capture sample rate.

Changing history, frequency, or resolution clears the display. Detailed resolution
better separates bass frequencies but increases the time needed to accumulate
each analysis window. The lowest notes can still be narrower than an FFT bin.
Pause freezes the display while capture continues; resuming begins a fresh history.
Use **Restart capture** to recover from an error or retry permission.

## Troubleshooting

- If prompted, grant access under System Settings → Privacy & Security → System
  Audio Recording, then restart capture. macOS may attribute the request to the
  helper or its launching application.
- If the display says it is waiting, play audio and check that the correct system
  output is active. Some protected or otherwise unavailable streams may not be
  capturable. An entirely silent stream is not proof of permission being denied.
- The capture helper restarts when the default output changes. Capture errors and
  buffer overruns are shown in the window rather than silently ignored.
- `make build` requires the macOS SDK and Swift compiler provided by Xcode or the
  command-line tools. The helper is deliberately macOS-specific; Windows and Linux
  capture backends are not yet implemented.
