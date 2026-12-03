import CoreAudio
import Foundation
import Darwin

struct CaptureError: Error, CustomStringConvertible {
    let description: String
}

func check(_ status: OSStatus, _ operation: String) throws {
    if status != noErr {
        throw CaptureError(description: "\(operation) failed (OSStatus \(status))")
    }
}

func writeAll(_ data: Data) -> Bool {
    data.withUnsafeBytes { bytes in
        guard let base = bytes.baseAddress else { return true }
        var offset = 0
        while offset < bytes.count {
            let count = Darwin.write(STDOUT_FILENO, base.advanced(by: offset), bytes.count - offset)
            if count <= 0 {
                if count < 0 && errno == EINTR { continue }
                return false
            }
            offset += count
        }
        return true
    }
}

final class Capture {
    private var tap: AudioObjectID = 0
    private var device: AudioObjectID = 0
    private var proc: AudioDeviceIOProcID?
    private let queue = DispatchQueue(label: "spectrogram.capture.writer")
    private let slots = DispatchSemaphore(value: 16)
    private var started = false

    func run() throws {
        let description = CATapDescription(stereoGlobalTapButExcludeProcesses: [])
        description.name = "Spectrogram system audio"
        description.isPrivate = true
        description.muteBehavior = .unmuted
        try check(AudioHardwareCreateProcessTap(description, &tap), "Create system audio tap")

        var address = AudioObjectPropertyAddress(
            mSelector: kAudioTapPropertyFormat,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var format = AudioStreamBasicDescription()
        var size = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        try check(AudioObjectGetPropertyData(tap, &address, 0, nil, &size, &format), "Read tap format")
        guard format.mFormatID == kAudioFormatLinearPCM,
              format.mFormatFlags & kAudioFormatFlagIsFloat != 0,
              format.mBitsPerChannel == 32,
              format.mChannelsPerFrame == 2,
              format.mFormatFlags & kAudioFormatFlagIsNonInterleaved == 0 else {
            throw CaptureError(description: "Unsupported tap audio format: \(format)")
        }

        let aggregate: [String: Any] = [
            kAudioAggregateDeviceNameKey: "Spectrogram capture",
            kAudioAggregateDeviceUIDKey: UUID().uuidString,
            kAudioAggregateDeviceIsPrivateKey: true,
            kAudioAggregateDeviceTapAutoStartKey: true,
            kAudioAggregateDeviceTapListKey: [[kAudioSubTapUIDKey: description.uuid.uuidString]],
        ]
        try check(AudioHardwareCreateAggregateDevice(aggregate as CFDictionary, &device), "Create capture device")

        let header = "SPECTROGRAM 1 \(Int(format.mSampleRate)) 2\n"
        guard writeAll(Data(header.utf8)) else {
            throw CaptureError(description: "Cannot write capture header")
        }

        try check(AudioDeviceCreateIOProcIDWithBlock(&proc, device, nil) { [self] _, input, _, _, _ in
            let buffers = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: input))
            guard buffers.count == 1 else {
                fputs("Unexpected capture buffer layout; restart capture.\n", stderr)
                exit(2)
            }
            let byteCount = Int(buffers[0].mDataByteSize)
            guard byteCount > 0 else { return }
            guard byteCount % 8 == 0, let pointer = buffers[0].mData else {
                fputs("Invalid capture audio buffer; restart capture.\n", stderr)
                exit(2)
            }
            guard slots.wait(timeout: .now()) == .success else {
                fputs("Capture buffer overflow; restart capture.\n", stderr)
                exit(2)
            }
            let audio = Data(bytes: pointer, count: byteCount)
            queue.async { [self] in
                defer { slots.signal() }
                var length = UInt32(audio.count).littleEndian
                let prefix = Data(bytes: &length, count: MemoryLayout<UInt32>.size)
                guard writeAll(prefix), writeAll(audio) else { exit(0) }
            }
        }, "Create audio callback")
        try check(AudioDeviceStart(device, proc), "Start audio capture (check system audio recording permission)")
        started = true
        var outputAddress = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDefaultOutputDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        try check(AudioObjectAddPropertyListenerBlock(
            AudioObjectID(kAudioObjectSystemObject), &outputAddress, queue
        ) { _, _ in
            fputs("Default output device changed; restarting capture.\n", stderr)
            exit(3)
        }, "Monitor default output device")
        dispatchMain()
    }

    deinit {
        if started { AudioDeviceStop(device, proc) }
        if let proc { AudioDeviceDestroyIOProcID(device, proc) }
        if device != 0 { AudioHardwareDestroyAggregateDevice(device) }
        if tap != 0 { AudioHardwareDestroyProcessTap(tap) }
    }
}

signal(SIGPIPE, SIG_IGN)
do {
    try Capture().run()
} catch {
    fputs("\(error)\n", stderr)
    exit(1)
}
