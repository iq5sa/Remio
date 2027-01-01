import Foundation

/// One message of the ADB protocol: a 24 byte header and its data.
struct AdbMessage: Equatable {
    enum Command: UInt32 {
        case connect = 0x4e58_4e43  // CNXN
        case auth = 0x4854_5541     // AUTH
        case open = 0x4e45_504f     // OPEN
        case okay = 0x5941_4b4f     // OKAY
        case write = 0x4554_5257    // WRTE
        case close = 0x4553_4c43    // CLSE
        case startTLS = 0x534c_5453 // STLS
    }

    static let headerSize = 24
    static let version: UInt32 = 0x0100_0001
    static let maxPayload = 256 * 1024

    var command: Command
    var arg0: UInt32
    var arg1: UInt32
    var payload = Data()

    var encoded: Data {
        var data = Data(capacity: Self.headerSize + payload.count)
        data.append(littleEndian: command.rawValue)
        data.append(littleEndian: arg0)
        data.append(littleEndian: arg1)
        data.append(littleEndian: UInt32(payload.count))
        // Newer TVs ignore this sum, older ones insist on it.
        data.append(littleEndian: payload.reduce(0) { $0 &+ UInt32($1) })
        data.append(littleEndian: command.rawValue ^ 0xffff_ffff)
        data.append(payload)
        return data
    }

    /// Takes the next whole message out of the buffer, or returns nil until more has arrived.
    static func take(from buffer: inout Data) throws -> AdbMessage? {
        guard buffer.count >= headerSize else { return nil }
        let raw = buffer.littleEndian(at: 0), size = Int(buffer.littleEndian(at: 12))
        guard let command = Command(rawValue: raw), buffer.littleEndian(at: 20) == raw ^ 0xffff_ffff,
              size <= maxPayload else {
            throw TvError("This device answered, but not like an Android TV with debugging turned on.")
        }
        guard buffer.count >= headerSize + size else { return nil }
        let start = buffer.startIndex + headerSize
        let message = AdbMessage(command: command, arg0: buffer.littleEndian(at: 4), arg1: buffer.littleEndian(at: 8),
                                 payload: Data(buffer[start..<start + size]))
        buffer = Data(buffer[(start + size)...])
        return message
    }
}
