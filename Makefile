UNAME_S := $(shell uname -s)

.PHONY: build run test

ifeq ($(UNAME_S),Darwin)
HELPER = build/SpectrogramCapture.app/Contents
build: $(HELPER)/MacOS/spectrogram-capture

$(HELPER)/MacOS/spectrogram-capture: native/capture.swift native/Info.plist
	mkdir -p $(HELPER)/MacOS
	cp native/Info.plist $(HELPER)/Info.plist
	xcrun swiftc -O -target $$(uname -m)-apple-macosx14.2 native/capture.swift -o $@
	codesign --force --sign - build/SpectrogramCapture.app
else ifeq ($(UNAME_S),Linux)
build:
	@echo "Linux uses the system PulseAudio-compatible audio server; no helper build is needed."
else
build:
	@echo "System Spectrogram supports macOS and Linux only." >&2
	@exit 1
endif

run: build
	uv run spectrogram $(ARGS)

test:
	uv run --extra dev pytest
