import Foundation

/// The key this phone identifies itself with. The TV remembers it after you accept the request there.
public protocol AdbSigner: Sendable {
    /// The public key in the form the TV stores it.
    var publicKey: Data { get }
    /// Signs the 20 bytes the TV sent, as if they were a SHA-1 digest (RSA, PKCS #1 v1.5).
    func sign(_ token: Data) throws -> Data
}

public enum AdbPublicKey {
    /// Android's own text format of an RSA 2048 key, made from a PKCS #1 public key (DER).
    public static func encode(pkcs1 der: Data, name: String) throws -> Data {
        var reader = DerReader(bytes: [UInt8](der))
        let (modulus, exponent) = try reader.publicKey()
        guard modulus.count == 256, exponent.count <= 4 else { throw TvError("This phone's key has the wrong size.") }

        // The lowest 32 bits come first.
        let n = stride(from: 252, through: 0, by: -4).map { at in
            modulus[at..<at + 4].reduce(UInt32(0)) { $0 << 8 | UInt32($1) }
        }
        // -1 / n[0] modulo 2^32, by Newton's method.
        var inverse: UInt32 = 1
        for _ in 0..<5 { inverse = inverse &* (2 &- n[0] &* inverse) }

        var data = Data()
        data.append(littleEndian: UInt32(n.count))
        data.append(littleEndian: 0 &- inverse)
        n.forEach { data.append(littleEndian: $0) }
        montgomerySquare(n).forEach { data.append(littleEndian: $0) }
        data.append(littleEndian: exponent.reduce(0) { $0 << 8 | UInt32($1) })
        return Data((data.base64EncodedString() + " " + name).utf8) + [0]
    }

    /// (2^2048)^2 modulo n, by doubling 1 that many times.
    private static func montgomerySquare(_ n: [UInt32]) -> [UInt32] {
        var value = [UInt32](repeating: 0, count: n.count)
        value[0] = 1
        for _ in 0..<(2 * 32 * n.count) {
            var carry: UInt32 = 0
            for index in value.indices {
                let next = value[index] >> 31
                value[index] = value[index] << 1 | carry
                carry = next
            }
            if carry == 1 || !isLess(value, n) {
                var borrow: UInt64 = 0
                for index in value.indices {
                    let difference = UInt64(value[index]) &- UInt64(n[index]) &- borrow
                    value[index] = UInt32(truncatingIfNeeded: difference)
                    borrow = difference >> 63
                }
            }
        }
        return value
    }

    private static func isLess(_ a: [UInt32], _ b: [UInt32]) -> Bool {
        for index in a.indices.reversed() where a[index] != b[index] { return a[index] < b[index] }
        return false
    }
}

/// Reads just enough DER for SEQUENCE { INTEGER modulus, INTEGER exponent }.
private struct DerReader {
    let bytes: [UInt8]
    var at = 0

    init(bytes: [UInt8]) { self.bytes = bytes }

    mutating func publicKey() throws -> (modulus: [UInt8], exponent: [UInt8]) {
        _ = try header(0x30)
        return (try integer(), try integer())
    }

    private mutating func byte() throws -> UInt8 {
        guard at < bytes.count else { throw TvError("This phone's key could not be read.") }
        defer { at += 1 }
        return bytes[at]
    }

    private mutating func header(_ tag: UInt8) throws -> Int {
        guard try byte() == tag else { throw TvError("This phone's key could not be read.") }
        let first = try byte()
        guard first & 0x80 != 0 else { return Int(first) }
        var size = 0
        for _ in 0..<min(4, first & 0x7f) { size = size << 8 | Int(try byte()) }
        return size
    }

    private mutating func integer() throws -> [UInt8] {
        let size = try header(0x02)
        guard size <= bytes.count - at else { throw TvError("This phone's key could not be read.") }
        defer { at += size }
        return Array(bytes[at..<at + size].drop { $0 == 0 })
    }
}
