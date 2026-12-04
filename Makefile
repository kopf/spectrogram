HELPER = build/SpectrogramCapture.app/Contents

.PHONY: build run test

build: $(HELPER)/MacOS/spectrogram-capture

$(HELPER)/MacOS/spectrogram-capture: native/capture.swift native/Info.plist
	mkdir -p $(HELPER)/MacOS
	cp native/Info.plist $(HELPER)/Info.plist
	xcrun swiftc -O -target $$(uname -m)-apple-macosx14.2 native/capture.swift -o $@
	codesign --force --sign - build/SpectrogramCapture.app

run: build
	uv run spectrogram $(ARGS)

test:
	uv run --extra dev pytest
