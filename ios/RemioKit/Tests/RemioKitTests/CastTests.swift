import XCTest
@testable import RemioKit

final class TransportStreamTests: XCTestCase {
    private func packets(_ data: Data) -> [[UInt8]] {
        XCTAssertEqual(data.count % 188, 0)
        let bytes = [UInt8](data)
        return stride(from: 0, to: bytes.count, by: 188).map { Array(bytes[$0..<$0 + 188]) }
    }

    /// What is left of a packet without its header and the optional part.
    private func payload(_ packet: [UInt8]) -> [UInt8] {
        Array(packet[(packet[3] & 0x20 == 0 ? 4 : 5 + Int(packet[4]))...])
    }

    func testTablesHaveValidChecksums() {
        var stream = TransportStream()
        for packet in packets(stream.tables()) {
            let section = Array(packet[5...]), size = 3 + Int(section[2])
            XCTAssertEqual(TransportStream.checksum(Array(section[0..<size])), 0)  // Includes its own checksum.
        }
    }

    func testEverySizeComesBackWhole() {
        var stream = TransportStream()
        for size in [1, 100, 150, 161, 162, 163, 164, 169, 170, 171, 183, 184, 185, 354, 355, 5000] {
            let body = (0..<size).map { UInt8(truncatingIfNeeded: $0 &* 7) }
            for made in [stream.video(Data(body), time: 90000, isKey: true), stream.audio(Data(body), time: 90000)] {
                let found = packets(made)
                XCTAssertTrue(found.allSatisfy { $0[0] == 0x47 })
                XCTAssertEqual(found.map { $0[1] & 0x40 != 0 }, found.indices.map { $0 == 0 })
                XCTAssertEqual(Array(found.flatMap(payload).dropFirst(14)), body, "\(size)")
            }
        }
    }

    func testPacketsAreCounted() {
        var stream = TransportStream()
        let all = packets(stream.video(Data(count: 4000), time: 0, isKey: false) + stream.video(Data(count: 10), time: 1, isKey: false))
        XCTAssertEqual(all.map { Int($0[3] & 15) }, all.indices.map { $0 % 16 })
    }

    func testSoundHeader() {
        XCTAssertEqual(adtsHeader(size: 200, rate: 44100, channels: 2), Data([0xFF, 0xF1, 0x50, 0x80, 0x19, 0xFF, 0xFC]))
        XCTAssertNil(adtsHeader(size: 200, rate: 12345, channels: 2))
    }
}

#if canImport(VideoToolbox)
import AVFoundation

/// Sends a made-up screen and sound through everything, and reads it like the TV does.
final class ScreenCasterTests: XCTestCase {
    private func picture(_ shade: UInt8) throws -> CVPixelBuffer {
        var made: CVPixelBuffer?
        let options = [kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary] as CFDictionary
        CVPixelBufferCreate(nil, 1125, 2436, kCVPixelFormatType_420YpCbCr8BiPlanarFullRange, options, &made)
        let image = try XCTUnwrap(made)
        CVPixelBufferLockBaseAddress(image, [])
        for plane in 0..<2 {
            let start = CVPixelBufferGetBaseAddressOfPlane(image, plane)!
            let row = CVPixelBufferGetBytesPerRowOfPlane(image, plane), rows = CVPixelBufferGetHeightOfPlane(image, plane)
            // The top half is light and the bottom half is dark, to see which way it is turned.
            for line in 0..<rows { memset(start + line * row, plane == 1 ? 128 : line < rows / 2 ? 230 : Int32(shade), row) }
        }
        CVPixelBufferUnlockBaseAddress(image, [])
        return image
    }

    private func sample(_ image: CVPixelBuffer, at time: Double) throws -> CMSampleBuffer {
        var format: CMVideoFormatDescription?
        CMVideoFormatDescriptionCreateForImageBuffer(allocator: nil, imageBuffer: image, formatDescriptionOut: &format)
        var timing = CMSampleTimingInfo(duration: .invalid, presentationTimeStamp: CMTime(seconds: time, preferredTimescale: 90000),
                                        decodeTimeStamp: .invalid)
        var made: CMSampleBuffer?
        CMSampleBufferCreateReadyWithImageBuffer(allocator: nil, imageBuffer: image, formatDescription: try XCTUnwrap(format),
                                                 sampleTiming: &timing, sampleBufferOut: &made)
        return try XCTUnwrap(made)
    }

    /// The format ReplayKit uses: 16 bits, big-endian, both sides together.
    private func tone(from first: Int, count: Int, at time: Double) throws -> CMSampleBuffer {
        var layout = AudioStreamBasicDescription(
            mSampleRate: 44100, mFormatID: kAudioFormatLinearPCM,
            mFormatFlags: kAudioFormatFlagIsSignedInteger | kAudioFormatFlagIsPacked | kAudioFormatFlagIsBigEndian,
            mBytesPerPacket: 4, mFramesPerPacket: 1, mBytesPerFrame: 4, mChannelsPerFrame: 2, mBitsPerChannel: 16, mReserved: 0)
        var format: CMAudioFormatDescription?
        CMAudioFormatDescriptionCreate(allocator: nil, asbd: &layout, layoutSize: 0, layout: nil, magicCookieSize: 0,
                                       magicCookie: nil, extensions: nil, formatDescriptionOut: &format)
        let samples = (first..<first + count).flatMap { index -> [Int16] in
            let level = Int16(sin(Double(index) * 2 * .pi * 440 / 44100) * 12000).bigEndian
            return [level, level]
        }
        var block: CMBlockBuffer?
        CMBlockBufferCreateWithMemoryBlock(allocator: nil, memoryBlock: nil, blockLength: count * 4, blockAllocator: nil,
                                           customBlockSource: nil, offsetToData: 0, dataLength: count * 4,
                                           flags: kCMBlockBufferAssureMemoryNowFlag, blockBufferOut: &block)
        CMBlockBufferReplaceDataBytes(with: samples, blockBuffer: try XCTUnwrap(block), offsetIntoDestination: 0, dataLength: count * 4)
        var made: CMSampleBuffer?
        CMAudioSampleBufferCreateReadyWithPacketDescriptions(
            allocator: nil, dataBuffer: try XCTUnwrap(block), formatDescription: try XCTUnwrap(format), sampleCount: count,
            presentationTimeStamp: CMTime(seconds: time, preferredTimescale: 44100), packetDescriptions: nil, sampleBufferOut: &made)
        return try XCTUnwrap(made)
    }

    func testTheTVGetsAPictureAndSound() async throws {
        let caster = try ScreenCaster(port: 0)
        caster.begin()
        defer { caster.stop() }
        var port: UInt16 = 0
        for _ in 0..<50 where port == 0 {
            try await Task.sleep(nanoseconds: 100_000_000)
            port = caster.port ?? 0
        }
        let secret = await Cast.secret(port: port)
        XCTAssertEqual(secret, caster.secret)

        let stranger = NetworkStream(host: "127.0.0.1", port: port)
        try await stranger.start()
        stranger.send(Data("GET /wrong/iphone.ts HTTP/1.1\r\n\r\n".utf8))
        let refusal = try await stranger.receive()
        XCTAssertTrue(String(decoding: refusal, as: UTF8.self).hasPrefix("HTTP/1.1 404"))

        let images = try (0..<8).map { try picture(UInt8($0 * 12)) }
        caster.show(try sample(images[0], at: CastServer.now), orientation: .up)
        let tv = NetworkStream(host: "127.0.0.1", port: port)
        try await tv.start()
        let path = try XCTUnwrap(URL(string: Cast.link(secret: caster.secret, host: "127.0.0.1", port: port))).path
        tv.send(Data("GET \(path) HTTP/1.1\r\n\r\n".utf8))
        let reading = Task { () -> Data in
            var all = Data()
            while let part = try? await tv.receive(), !part.isEmpty { all.append(part) }
            return all
        }
        let start = CastServer.now
        for step in 0..<90 {  // Upright, then on its side, then still
            let time = start + Double(step) / 30
            try await Task.sleep(nanoseconds: UInt64(max(0, time - CastServer.now) * 1e9))
            if step < 60 { caster.show(try sample(images[step % 8], at: time), orientation: step < 30 ? .up : .right) }
            caster.play(try tone(from: step * 1470, count: 1470, at: time))
        }
        tv.close()
        let answer = await reading.value
        let body = try XCTUnwrap(answer.range(of: Data("\r\n\r\n".utf8)))
        let stream = Data(answer[body.upperBound...])
        if let folder = ProcessInfo.processInfo.environment["REMIO_CAST_OUT"] {
            try stream.write(to: URL(fileURLWithPath: folder).appendingPathComponent("iphone.ts"))
        }
        let packets = stride(from: 0, to: stream.count - 187, by: 188).map { [UInt8](stream[$0 + stream.startIndex..<$0 + stream.startIndex + 188]) }
        XCTAssertTrue(packets.allSatisfy { $0[0] == 0x47 })
        XCTAssertEqual(packets.first.map { Int($0[1] & 31) << 8 | Int($0[2]) }, 0)  // The tables come first.
        func starts(_ pid: Int) -> Int { packets.filter { $0[1] == 0x40 | UInt8(pid >> 8) && $0[2] == UInt8(pid & 255) }.count }
        XCTAssertGreaterThan(starts(0x100), 35)  // Also while the screen stood still
        XCTAssertGreaterThan(starts(0x101), 60)
    }
}
#endif
