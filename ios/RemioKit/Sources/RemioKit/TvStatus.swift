import Foundation

/// What the TV is doing, read from Android's own reports.
public struct TvStatus: Equatable, Sendable {
    public struct Media: Equatable, Sendable {
        public var package: String
        public var state: String
        public var position: Int
        /// Stays the same while the same video plays.
        public var id: String
        public var title: String
        public var subtitle: String
        public var isPlaying: Bool { state == "PLAYING" }
    }

    public var awake = false
    public var window = ""
    public var app = ""
    public var volume: Int?
    public var volumeMax = 100
    public var muted = false
    /// Seconds until the sleep timer turns the TV off.
    public var timer: Int?
    public var media: Media?
    /// Each app's player state.
    public var sessions: [String: String] = [:]

    static let timerFile = "/data/local/tmp/joodtv_sleep"
    static let timerMark = "joodtv-sleep-timer"
    static let states = [1: "STOPPED", 2: "PAUSED", 3: "PLAYING", 6: "BUFFERING", 7: "ERROR"]

    static let script = """
    echo '@@uptime'; cat /proc/uptime
    echo '@@power'; dumpsys power 2>/dev/null | grep mWakefulness=
    echo '@@focus'; dumpsys window 2>/dev/null | grep mCurrentFocus
    echo '@@volume'; dumpsys audio 2>/dev/null | grep -A8 -- '- STREAM_MUSIC:'
    echo '@@timer'; F=\(timerFile); if [ -f $F ]; then read P E < $F; if grep -q \(timerMark) /proc/$P/cmdline 2>/dev/null; then echo $((E - $(date +%s))); fi; fi
    echo '@@media'; dumpsys media_session 2>/dev/null; true
    """

    public init(parsing text: String) {
        var parts: [String: String] = [:]
        for chunk in ("\n" + text).components(separatedBy: "\n@@").dropFirst() {
            let pieces = chunk.split(separator: "\n", maxSplits: 1, omittingEmptySubsequences: false)
            parts[String(pieces[0]).trimmed] = pieces.count > 1 ? String(pieces[1]) : ""
        }
        func number(_ pattern: String, _ source: String) -> Int? {
            parts[source]?.firstMatch(pattern).flatMap { Int($0[1]) }
        }
        window = parts["focus"]?.allMatches("mCurrentFocus=Window\\{\\S+ \\S+ ([^}]+)\\}").last?[1].trimmed ?? ""
        app = window.contains("/") ? String(window.prefix { $0 != "/" }) : ""
        awake = parts["power"]?.contains("Awake") ?? false
        volume = number("streamVolume:\\s*(\\d+)", "volume")
        volumeMax = number("Max:\\s*(\\d+)", "volume") ?? 100
        muted = parts["volume"]?.firstMatch("Muted:\\s*true") != nil
        timer = number("(-?\\d+)", "timer")

        let uptime = (parts["uptime"]?.firstMatch("([\\d.]+)").flatMap { Double($0[1]) } ?? 0) * 1000
        // Every player's part starts with its ownerPid line.
        var blocks: [String] = []
        for line in (parts["media"] ?? "").components(separatedBy: "\n") {
            if line.firstMatch("^\\s+ownerPid=") != nil {
                blocks.append(line)
            } else if !blocks.isEmpty {
                blocks[blocks.count - 1] += "\n" + line
            }
        }
        for block in blocks {
            guard let owner = block.firstMatch("package=(\\S+)")?[1],
                  let state = block.firstMatch("state=PlaybackState \\{state=(?:\\w+\\()?(\\d+)").flatMap({ Int($0[1]) }),
                  sessions[owner] == nil else { continue }
            sessions[owner] = Self.states[state] ?? ""
        }
        media = blocks.lazy.compactMap { Self.media(in: $0, uptime: uptime) }.first
    }

    private static func media(in block: String, uptime: Double) -> Media? {
        guard block.contains("active=true"),
              let found = block.firstMatch("state=PlaybackState \\{state=(?:(\\w+)\\()?(\\d+)\\)?, position=(-?\\d+)"
                                           + ".*?speed=([\\d.]+), updated=(\\d+)") else { return nil }
        let state = found[1].isEmpty ? Int(found[2]).flatMap { states[$0] } ?? "" : found[1]
        guard ["PLAYING", "PAUSED", "BUFFERING"].contains(state) else { return nil }
        var position = Double(found[3]) ?? 0
        if state == "PLAYING", uptime > 0 {
            position += max(0, uptime - (Double(found[5]) ?? 0)) * (Double(found[4]) ?? 1)
        }
        var labels = (block.firstMatch("metadata: size=\\d+, description=(.*)")?[1] ?? "")
            .components(separatedBy: ", ").map(\.trimmed).filter { !$0.isEmpty && $0 != "null" }
        let id = labels.joined(separator: " ")
        if let first = labels.first, first.firstMatch("\\?\\w+=|://") != nil {
            labels = []  // A raw download link, not a title.
        }
        return Media(package: block.firstMatch("package=(\\S+)")?[1] ?? "", state: state,
                     position: Int(min(max(position / 1000, 0), 1e9)), id: id,
                     title: labels.first ?? "", subtitle: labels.count > 1 ? labels[1] : "")
    }
}
