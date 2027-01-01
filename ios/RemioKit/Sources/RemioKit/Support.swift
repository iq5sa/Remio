import Foundation

/// A problem worth showing to the user as it is.
public struct TvError: LocalizedError, Equatable, Sendable {
    public let message: String
    public init(_ message: String) { self.message = message }
    public var errorDescription: String? { message }
}

extension String {
    /// The groups of the first match; group 0 is the whole match, and a group that took no part is "".
    func firstMatch(_ pattern: String) -> [String]? { allMatches(pattern).first }

    func allMatches(_ pattern: String) -> [[String]] {
        guard let regex = try? NSRegularExpression(pattern: pattern, options: [.anchorsMatchLines]) else { return [] }
        return regex.matches(in: self, range: NSRange(startIndex..., in: self)).map { match in
            (0..<match.numberOfRanges).map { index in
                Range(match.range(at: index), in: self).map { String(self[$0]) } ?? ""
            }
        }
    }

    var trimmed: String { trimmingCharacters(in: .whitespacesAndNewlines) }

    var lines: [String] { split(whereSeparator: \.isNewline).map(String.init) }

    /// Safe to put in a shell command on the TV.
    public var shellQuoted: String {
        let safe = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789@%+=:,./-_")
        if !isEmpty, unicodeScalars.allSatisfy(safe.contains) { return self }
        return "'" + replacingOccurrences(of: "'", with: "'\"'\"'") + "'"
    }
}

extension Data {
    mutating func append(littleEndian value: UInt32) {
        append(contentsOf: [UInt8(truncatingIfNeeded: value), UInt8(truncatingIfNeeded: value >> 8),
                            UInt8(truncatingIfNeeded: value >> 16), UInt8(truncatingIfNeeded: value >> 24)])
    }

    /// Counted from the start of this data, also when it is a slice.
    func littleEndian(at offset: Int) -> UInt32 {
        let start = startIndex + offset
        return (0..<4).reduce(0) { $0 | UInt32(self[start + $1]) << (8 * UInt32($1)) }
    }
}

/// 3725 -> "1:02:05"
public func clock(_ seconds: Int) -> String {
    let seconds = max(0, seconds), rest = seconds % 3600
    return seconds >= 3600 ? String(format: "%d:%02d:%02d", seconds / 3600, rest / 60, rest % 60)
        : String(format: "%d:%02d", rest / 60, rest % 60)
}

public enum TimeInput: Equatable, Sendable {
    case to(Int), jump(Int), percent(Int)

    /// "1:02:03", "12:30" or "90" is a time; "+30" or "-1:00" is a jump; "50%" is a share.
    public init(_ text: String) throws {
        let text = text.filter { !$0.isWhitespace }
        if let share = text.firstMatch("^([0-9]{1,3})%$").flatMap({ Int($0[1]) }), share <= 100 {
            self = .percent(share)
            return
        }
        let match = text.firstMatch("^([+-]?)((?:[0-9]{1,6}:){0,2}[0-9]{1,6})$")
        let parts = (match?[2] ?? "").split(separator: ":").compactMap { Int($0) }
        guard let match, !parts.isEmpty, parts.dropFirst().allSatisfy({ $0 < 60 }) else {
            throw TvError("Write a time like 12:30, 1:05:00, +30, -30 or 50%.")
        }
        let seconds = parts.reduce(0) { $0 * 60 + $1 }
        self = match[1].isEmpty ? .to(seconds) : .jump(match[1] == "-" ? -seconds : seconds)
    }
}
