# System Spectrogram

A live, scrolling spectrogram of system audio, inspired by the foobar2000 visualizer.
Audio stays on the computer; the app does not record, export, or transmit it.

## Requirements and running

- macOS 14.2+, with the Xcode command-line tools (`xcode-select --install`); or
- Linux with a running PulseAudio-compatible server (PulseAudio or PipeWire with
  `pipewire-pulse`) and the `pactl`/`parec` commands (`pulseaudio-utils` on many
  distributions).
- [uv](https://docs.astral.sh/uv/) for the Python environment.

From the project directory:

```sh
uv sync --extra dev
make run
```

On macOS, `make run` builds a small Swift Core Audio helper in a locally signed app
bundle and starts the Python UI. The bundle provides the identity and usage
description needed for macOS system-audio permission; it is not a distributable
signed app. The first time capture starts, allow system audio recording when
prompted. On Linux, `make run` captures the monitor source for the default output
through PulseAudio or PipeWire. No virtual audio driver is required, and playback
is not muted.

To run tests, use `make test`. To start without rebuilding, use `uv run spectrogram`
after `make build`. If required capture tools or the macOS helper are missing,
the application reports the problem and exits before opening a window. On Ubuntu
and Debian, install the Linux tools with `sudo apt install pulseaudio-utils`.

## Command-line options

All display settings can be set at startup. Run `uv run spectrogram --help` for
the complete list:

| Option | Values | Default |
| --- | --- | --- |
| `--history` | `5`, `10`, `25`, or `60` seconds | `25` |
| `--min-hz`, `--max-hz` | Frequency range in Hz | `16.35`, `17000` |
| `--floor-db`, `--ceiling-db` | Display intensity range in dB | `-90`, `0` |
| `--resolution` | `fast`, `balanced`, `detailed` | `detailed` |
| `--palette` | `fire`, `ice`, `grayscale` | `fire` |
| `--paused` | Start with the display paused | Not paused |
| `--no-controls` | Hide controls and status | Controls shown |
| `--no-axes` | Hide both frequency and time axes | Axes shown |

For example:

```sh
make run ARGS="--resolution fast --history 10 --no-controls --no-axes"
```

With both controls and axes hidden, only the spectrogram is shown in the window;
errors still appear in a dialog. A hidden paused display can be resumed by
restarting without `--paused`. The actual capture sample rate determines the
maximum valid frequency, so an out-of-range value is reported after capture starts.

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

- On macOS, if prompted, grant access under System Settings → Privacy & Security →
  System Audio Recording, then restart capture. macOS may attribute the request to
  the helper or its launching application.
- On Linux, make sure PulseAudio or PipeWire with `pipewire-pulse` is running, the
  intended output is the default, and `pactl`/`parec` are installed.
- If the display says it is waiting, play audio and check that the correct system
  output is active. Some protected or otherwise unavailable streams may not be
  capturable. An entirely silent stream is not proof of permission being denied.
- On macOS, the capture helper restarts when the default output changes. On Linux,
  restart capture after changing the default output. Capture errors and buffer
  overruns are shown in the window rather than silently ignored.
- `make build` requires the macOS SDK and Swift compiler provided by Xcode or the
  command-line tools on macOS. Linux does not build a helper; Windows is not
  supported.
