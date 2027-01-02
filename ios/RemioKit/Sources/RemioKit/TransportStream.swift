import Foundation

/// Packs H.264 video and AAC sound into an MPEG transport stream, which VLC can join at any moment.
/// Times count in 1/90000 of a second.
struct TransportStream {
    static let packetSize = 188
    private static let tablePID = 0x1000, videoPID = 0x100, audioPID = 0x101
    /// How far the stream's clock runs behind its pictures, so that they arrive before they are due.
    private static let lead: Int64 = 9000

    private var counters: [Int: UInt8] = [:]

    /// What is in the stream. Players need it before anything else.
    mutating func tables() -> Data {
        let list = section(0x00, [0x00, 0x01, 0xE0 | UInt8(Self.tablePID >> 8), UInt8(Self.tablePID & 0xFF)])
        func entry(_ type: UInt8, _ pid: Int) -> [UInt8] { [type, 0xE0 | UInt8(pid >> 8), UInt8(pid & 0xFF), 0xF0, 0] }
        let clock: [UInt8] = [0xE0 | UInt8(Self.videoPID >> 8), UInt8(Self.videoPID & 0xFF), 0xF0, 0]
        let content = section(0x02, clock + entry(0x1B, Self.videoPID) + entry(0x0F, Self.audioPID))
        return table(0, list) + table(Self.tablePID, content)
    }

    /// One picture, with start codes between its parts.
    mutating func video(_ picture: Data, time: Int64, isKey: Bool) -> Data {
        packets(Self.videoPID, pes(0xE0, picture, time: time, sized: false), clock: max(0, time - Self.lead), isKey: isKey)
    }

    /// One or more AAC packets with their ADTS headers.
    mutating func audio(_ sound: Data, time: Int64) -> Data {
        packets(Self.audioPID, pes(0xC0, sound, time: time, sized: true), clock: nil, isKey: false)
    }

    // MARK: Parts

    private func pes(_ stream: UInt8, _ body: Data, time: Int64, sized: Bool) -> Data {
        let time = UInt64(max(0, time)) & 0x1_FFFF_FFFF
        let size = sized && body.count + 8 <= 0xFFFF ? body.count + 8 : 0  // Zero means "until the next one".
        let head: [UInt8] = [
            0, 0, 1, stream, UInt8(size >> 8), UInt8(size & 0xFF), 0x84, 0x80, 5,
            0x21 | UInt8(time >> 30) << 1, UInt8(time >> 22 & 0xFF), UInt8(time >> 14 & 0xFE) | 1,
            UInt8(time >> 7 & 0xFF), UInt8(time << 1 & 0xFE) | 1,
        ]
        return Data(head) + body
    }

    private mutating func packets(_ pid: Int, _ payload: Data, clock: Int64?, isKey: Bool) -> Data {
        let bytes = [UInt8](payload)
        var made = Data(capacity: (bytes.count / 184 + 2) * Self.packetSize)
        var at = 0
        while at < bytes.count {
            var extra: [UInt8] = []  // The optional part between the header and the payload
            if at == 0, let clock {
                let clock = UInt64(clock) & 0x1_FFFF_FFFF
                extra = [isKey ? 0x50 : 0x10, UInt8(clock >> 25 & 0xFF), UInt8(clock >> 17 & 0xFF), UInt8(clock >> 9 & 0xFF),
                         UInt8(clock >> 1 & 0xFF), UInt8(clock & 1) << 7 | 0x7E, 0]
            }
            let left = bytes.count - at
            var used = extra.isEmpty ? 0 : extra.count + 1
            if left < 184 - used {  // Fill the last packet up.
                used = 184 - left
                if extra.isEmpty, used > 1 { extra = [0] }
                extra += [UInt8](repeating: 0xFF, count: used - 1 - extra.count)
            }
            let size = 184 - used
            made.append(contentsOf: header(pid, first: at == 0, hasExtra: used > 0))
            if used > 0 { made.append(UInt8(extra.count)) }
            made.append(contentsOf: extra)
            made.append(contentsOf: bytes[at..<at + size])
            at += size
        }
        return made
    }

    private mutating func header(_ pid: Int, first: Bool, hasExtra: Bool) -> [UInt8] {
        let count = counters[pid, default: 0]
        counters[pid] = (count + 1) & 0x0F
        return [0x47, (first ? 0x40 : 0) | UInt8(pid >> 8), UInt8(pid & 0xFF), (hasExtra ? 0x30 : 0x10) | count]
    }

    private mutating func table(_ pid: Int, _ section: [UInt8]) -> Data {
        let body = header(pid, first: true, hasExtra: false) + [0] + section
        return Data(body + [UInt8](repeating: 0xFF, count: Self.packetSize - body.count))
    }

    private func section(_ id: UInt8, _ body: [UInt8]) -> [UInt8] {
        let size = body.count + 9
        let bytes = [id, 0xB0, UInt8(size), 0, 1, 0xC1, 0, 0] + body
        let sum = Self.checksum(bytes)
        return bytes + [UInt8(sum >> 24), UInt8(sum >> 16 & 0xFF), UInt8(sum >> 8 & 0xFF), UInt8(sum & 0xFF)]
    }

    static func checksum(_ bytes: [UInt8]) -> UInt32 {
        bytes.reduce(0xFFFF_FFFF) { sum, byte in
            (0..<8).reduce(sum ^ UInt32(byte) << 24) { sum, _ in sum & 0x8000_0000 == 0 ? sum << 1 : sum << 1 ^ 0x04C1_1DB7 }
        }
    }
}

/// The seven bytes before each AAC packet.
func adtsHeader(size: Int, rate: Int, channels: Int) -> Data? {
    let rates = [96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000]
    guard let index = rates.firstIndex(of: rate), (1...2).contains(channels) else { return nil }
    let total = size + 7
    return Data([0xFF, 0xF1, 0x40 | UInt8(index) << 2, UInt8(channels) << 6 | UInt8(total >> 11 & 3),
                 UInt8(total >> 3 & 0xFF), UInt8(total & 7) << 5 | 0x1F, 0xFC])
}
