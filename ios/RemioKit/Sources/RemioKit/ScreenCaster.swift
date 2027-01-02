#if canImport(VideoToolbox) && canImport(Network)
import AVFoundation
import CoreMedia
import Foundation
import ImageIO
import VideoToolbox

/// Turns the phone's screen and sound into a stream that the TV can play.
/// It runs in the broadcast extension, which iOS stops when it uses more than 50 MB.
public final class ScreenCaster: @unchecked Sendable {
    // The TV always gets the same wide picture, so that turning the phone never interrupts it.
    static let width = 1600, height = 900
    private static let frameGap = 1.0 / 32, stillGap = 0.1

    private let queue = DispatchQueue(label: "remio.cast", qos: .userInteractive)
    private let server: CastServer
    private let pictures: PictureEncoder
    private let sound = SoundEncoder()
    private var stream = TransportStream()
    private var start: Double?
    private var lastPicture = 0.0
    private var sinceTables = 0
    private var lastViewer = CastServer.now
    private var ticker: DispatchSourceTimer?
    private var stopped = false

    /// Called once when the broadcast can't go on, with a message for the user.
    public var onEnd: (TvError) -> Void = { _ in }

    public var secret: String { server.secret }
    var port: UInt16? { server.port }

    public init(port: UInt16 = Cast.port) throws {
        server = try CastServer(port: port, queue: queue)
        pictures = try PictureEncoder(width: Self.width, height: Self.height)
    }

    public func begin() {
        queue.sync {
            pictures.onPicture = { [weak self] picture, time, isKey in
                self?.queue.async { self?.send(picture, time, isKey) }
            }
            server.onNeedsKey = { [weak self] in self?.pictures.wantsKey = true }
            server.onFailure = { [weak self] _ in self?.end("Mirroring could not start. Stop it, wait a moment, then try again.") }
            server.start()
            lastViewer = CastServer.now
            let ticker = DispatchSource.makeTimerSource(queue: queue)
            ticker.schedule(deadline: .now(), repeating: Self.stillGap / 2)
            ticker.setEventHandler { [weak self] in self?.tick() }
            ticker.resume()
            self.ticker = ticker
        }
    }

    public func stop() {
        queue.sync {
            stopped = true
            ticker?.cancel()
            ticker = nil
            server.stop()
            pictures.stop()
        }
    }

    public func show(_ buffer: CMSampleBuffer, orientation: CGImagePropertyOrientation) {
        guard let image = CMSampleBufferGetImageBuffer(buffer) else { return }
        let time = CMSampleBufferGetPresentationTimeStamp(buffer).seconds
        queue.sync {
            // Every picture is kept, because the last one before the screen stands still must reach the TV.
            guard !stopped, pictures.show(image, orientation: orientation) else { return }
            if time - lastPicture >= Self.frameGap { encode(at: time) }
        }
    }

    public func play(_ buffer: CMSampleBuffer) {
        queue.sync {
            guard !stopped, server.hasViewers, let start else { return }
            for part in sound.encode(buffer) where part.time >= start {
                server.send(stream.audio(part.data, time: ticks(part.time, start)), isKey: false)
            }
        }
    }

    // MARK: On the queue

    private func encode(at time: Double) {
        guard server.hasViewers, time > lastPicture else { return }
        lastPicture = time
        pictures.encode(at: time)
    }

    /// iOS sends nothing while the screen stands still, but a player would stop and wait.
    private func tick() {
        let now = CastServer.now
        if server.hasViewers {
            lastViewer = now
            if now - lastPicture >= Self.stillGap, pictures.hasPicture { encode(at: now) }
        } else if now - lastViewer > 45 {
            end("Mirroring stopped, because the TV isn't showing it.")
        }
    }

    private func end(_ message: String) {
        guard !stopped else { return }
        stopped = true
        onEnd(TvError(message))
    }

    private func ticks(_ time: Double, _ start: Double) -> Int64 { Int64((time - start + 1) * 90000) }

    private func send(_ picture: Data, _ time: Double, _ isKey: Bool) {
        guard !stopped else { return }
        let start = start ?? time
        self.start = start
        var data = Data()
        sinceTables += 1
        if isKey || sinceTables >= 15 {
            data = stream.tables()
            sinceTables = 0
        }
        data += stream.video(picture, time: ticks(time, start), isKey: isKey)
        server.send(data, isKey: isKey)
    }
}

extension CastServer {
    /// The clock that iOS uses for the screen and the sound.
    static var now: Double { CMClockGetTime(CMClockGetHostTimeClock()).seconds }
}

private func check(_ status: OSStatus, _ what: String) throws {
    if status != noErr { throw TvError("Mirroring could not start (\(what) \(status)).") }
}

/// Fits each picture into a wide black one, and encodes it as H.264.
final class PictureEncoder {
    private let session: VTCompressionSession
    private let scaler: VTPixelTransferSession
    private let turner: VTPixelRotationSession
    private let wide: CVPixelBufferPool, tall: CVPixelBufferPool
    private var current: CVPixelBuffer?
    var wantsKey = true
    /// The picture with start codes, its time, and whether it is complete. Called on another queue.
    var onPicture: (Data, Double, Bool) -> Void = { _, _, _ in }
    var hasPicture: Bool { current != nil }

    init(width: Int, height: Int) throws {
        func pool(_ width: Int, _ height: Int) throws -> CVPixelBufferPool {
            let format: [CFString: Any] = [
                kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
                kCVPixelBufferWidthKey: width, kCVPixelBufferHeightKey: height,
                kCVPixelBufferIOSurfacePropertiesKey: [:] as [CFString: Any],
            ]
            var made: CVPixelBufferPool?
            try check(CVPixelBufferPoolCreate(nil, nil, format as CFDictionary, &made), "pool")
            return made!
        }
        (wide, tall) = (try pool(width, height), try pool(height, width))

        var scaler: VTPixelTransferSession?
        try check(VTPixelTransferSessionCreate(allocator: nil, pixelTransferSessionOut: &scaler), "scaler")
        self.scaler = scaler!
        VTSessionSetProperty(self.scaler, key: kVTPixelTransferPropertyKey_ScalingMode, value: kVTScalingMode_Letterbox)
        VTSessionSetProperty(self.scaler, key: kVTPixelTransferPropertyKey_RealTime, value: kCFBooleanTrue)
        var turner: VTPixelRotationSession?
        try check(VTPixelRotationSessionCreate(nil, &turner), "turner")
        self.turner = turner!

        var session: VTCompressionSession?
        try check(VTCompressionSessionCreate(
            allocator: nil, width: Int32(width), height: Int32(height), codecType: kCMVideoCodecType_H264,
            encoderSpecification: nil, imageBufferAttributes: nil, compressedDataAllocator: nil, outputCallback: nil,
            refcon: nil, compressionSessionOut: &session), "encoder")
        self.session = session!
        let options: [CFString: Any] = [
            kVTCompressionPropertyKey_RealTime: true,
            kVTCompressionPropertyKey_ProfileLevel: kVTProfileLevel_H264_Main_AutoLevel,
            kVTCompressionPropertyKey_AllowFrameReordering: false,
            kVTCompressionPropertyKey_AverageBitRate: 6_000_000,
            kVTCompressionPropertyKey_ExpectedFrameRate: 30,
            kVTCompressionPropertyKey_MaxKeyFrameIntervalDuration: 2,
        ]
        for (key, value) in options { VTSessionSetProperty(self.session, key: key, value: value as CFTypeRef) }
        try check(VTCompressionSessionPrepareToEncodeFrames(self.session), "encoder")
    }

    func stop() {
        current = nil
        VTCompressionSessionInvalidate(session)
    }

    /// Few pictures may exist at once. When all are busy, this one is skipped.
    private func empty(_ pool: CVPixelBufferPool) -> CVPixelBuffer? {
        var made: CVPixelBuffer?
        let limit = [kCVPixelBufferPoolAllocationThresholdKey: 5] as CFDictionary
        CVPixelBufferPoolCreatePixelBufferWithAuxAttributes(nil, pool, limit, &made)
        return made
    }

    /// Takes over a new picture. iOS always sends the screen upright and says how it is turned.
    func show(_ image: CVPixelBuffer, orientation: CGImagePropertyOrientation) -> Bool {
        let turn: CFString?
        switch orientation {
        case .left, .leftMirrored: turn = kVTRotation_CCW90
        case .right, .rightMirrored: turn = kVTRotation_CW90
        case .down, .downMirrored: turn = kVTRotation_180
        default: turn = nil
        }
        let onSide = turn == kVTRotation_CCW90 || turn == kVTRotation_CW90
        guard let scaled = empty(onSide ? tall : wide),
              VTPixelTransferSessionTransferImage(scaler, from: image, to: scaled) == noErr else { return false }
        guard let turn else {
            current = scaled
            return true
        }
        guard let turned = empty(wide), VTSessionSetProperty(turner, key: kVTPixelRotationPropertyKey_Rotation, value: turn) == noErr,
              VTPixelRotationSessionRotateImage(turner, scaled, turned) == noErr else { return false }
        current = turned
        return true
    }

    func encode(at time: Double) {
        guard let current else { return }
        let options = wantsKey ? [kVTEncodeFrameOptionKey_ForceKeyFrame: true] as CFDictionary : nil
        let status = VTCompressionSessionEncodeFrame(
            session, imageBuffer: current, presentationTimeStamp: CMTime(seconds: time, preferredTimescale: 90000),
            duration: .invalid, frameProperties: options, infoFlagsOut: nil
        ) { [weak self] status, _, sample in
            guard status == noErr, let sample, let (data, isKey) = Self.startCodes(sample) else { return }
            self?.onPicture(data, CMSampleBufferGetPresentationTimeStamp(sample).seconds, isKey)
        }
        if status == noErr { wantsKey = false }
    }

    /// Replaces the sizes between the parts with start codes, and adds what a player needs to begin here.
    private static func startCodes(_ sample: CMSampleBuffer) -> (Data, Bool)? {
        guard let block = CMSampleBufferGetDataBuffer(sample) else { return nil }
        let info = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false) as? [[CFString: Any]]
        let isKey = info?.first?[kCMSampleAttachmentKey_NotSync] as? Bool != true
        let code: [UInt8] = [0, 0, 0, 1]
        var made = Data(code + [0x09, 0xF0])
        if isKey, let format = CMSampleBufferGetFormatDescription(sample) {
            for index in 0..<2 {  // How the video is coded
                var start: UnsafePointer<UInt8>?
                var size = 0
                guard CMVideoFormatDescriptionGetH264ParameterSetAtIndex(
                    format, parameterSetIndex: index, parameterSetPointerOut: &start, parameterSetSizeOut: &size,
                    parameterSetCountOut: nil, nalUnitHeaderLengthOut: nil) == noErr, let start else { return nil }
                made.append(contentsOf: code)
                made.append(start, count: size)
            }
        }
        let length = CMBlockBufferGetDataLength(block)
        var bytes = [UInt8](repeating: 0, count: length)
        guard CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: length, destination: &bytes) == noErr else { return nil }
        var at = 0
        while at + 4 <= length {
            let size = bytes[at..<at + 4].reduce(0) { $0 << 8 | Int($1) }
            guard size > 0, at + 4 + size <= length else { break }
            made.append(contentsOf: code)
            made.append(contentsOf: bytes[at + 4..<at + 4 + size])
            at += 4 + size
        }
        return (made, isKey)
    }
}

/// Encodes the sound of the phone's apps as AAC.
final class SoundEncoder {
    private static let delay = 2112.0  // Silent samples that every AAC stream starts with
    private var converter: AVAudioConverter?
    private var first = 0.0  // The time of the first sample
    private var taken = 0.0, made = 0.0  // Samples

    func encode(_ buffer: CMSampleBuffer) -> [(data: Data, time: Double)] {
        let count = CMSampleBufferGetNumSamples(buffer), time = CMSampleBufferGetPresentationTimeStamp(buffer).seconds
        guard count > 0, let description = CMSampleBufferGetFormatDescription(buffer) else { return [] }
        let format = AVAudioFormat(cmAudioFormatDescription: description), rate = format.sampleRate
        if converter?.inputFormat != format {
            let channels = min(2, format.channelCount)
            guard let output = AVAudioFormat(settings: [AVFormatIDKey: kAudioFormatMPEG4AAC, AVSampleRateKey: rate,
                                                        AVNumberOfChannelsKey: channels]),
                  let new = AVAudioConverter(from: format, to: output) else { return [] }
            new.bitRate = 64000 * Int(channels)
            (converter, first, taken, made) = (new, time, 0, 0)
        }
        guard let converter, let input = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(count)) else { return [] }
        input.frameLength = AVAudioFrameCount(count)
        guard CMSampleBufferCopyPCMDataIntoAudioBufferList(buffer, at: 0, frameCount: Int32(count),
                                                           into: input.mutableAudioBufferList) == noErr else { return [] }
        let gap = time - (first + taken / rate)
        if abs(gap) > 0.08 { first += gap }  // Nothing played for a while.
        taken += Double(count)

        var parts: [(Data, Double)] = []
        var given = false
        while true {
            let output = AVAudioCompressedBuffer(format: converter.outputFormat, packetCapacity: 8,
                                                 maximumPacketSize: max(converter.maximumOutputPacketSize, 2048))
            var problem: NSError?
            let status = converter.convert(to: output, error: &problem) { _, state in
                state.pointee = given ? .noDataNow : .haveData
                defer { given = true }
                return given ? nil : input
            }
            guard status != .error, output.packetCount > 0, let packets = output.packetDescriptions else { break }
            for index in 0..<Int(output.packetCount) {
                let packet = packets[index], size = Int(packet.mDataByteSize)
                if let header = adtsHeader(size: size, rate: Int(rate), channels: Int(converter.outputFormat.channelCount)) {
                    let body = Data(bytes: output.data + Int(packet.mStartOffset), count: size)
                    parts.append((header + body, first + (made - Self.delay) / rate))
                }
                made += 1024
            }
            if status != .haveData { break }
        }
        return parts
    }
}
#endif
