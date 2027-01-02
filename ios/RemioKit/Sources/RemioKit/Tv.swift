import Foundation

/// What `Tv` needs from a connection, so that tests can use a pretend TV.
public protocol TvLink: Sendable {
    func shell(_ command: String, timeout: Double) async throws -> String
    func typeInShell(_ line: String) async throws
    func push(_ data: Data, to path: String, timeout: Double) async throws
    func output(of service: String, timeout: Double) async throws -> Data
}

extension AdbConnection: TvLink {}

/// The small Java program that reads and seeks the player. It is the same file the desktop app uses.
public struct MediaHelper: Sendable {
    let jar: Data
    let version: String
    /// `version` is the start of the file's SHA-256, as on the desktop, so both share one copy on the TV.
    public init(jar: Data, version: String) { (self.jar, self.version) = (jar, version) }
}

public struct Progress: Equatable, Sendable {
    public var package: String
    public var playing: Bool
    public var position: Double
    public var duration: Double
    public var canSeek: Bool
    public var title: String
}

/// Everything the remote can do on one TV. The commands are the ones from jood_tv_core.py.
public struct Tv: Sendable {
    let link: any TvLink
    let helper: MediaHelper?
    let appName: @Sendable (String) -> String
    let trustsHTTPS: @Sendable (URL) async -> Bool

    public init(link: any TvLink, helper: MediaHelper?,
                appName: @escaping @Sendable (String) -> String = { Catalog.name(of: $0) },
                trustsHTTPS: @escaping @Sendable (URL) async -> Bool = { _ in true }) {
        (self.link, self.helper, self.appName, self.trustsHTTPS) = (link, helper, appName, trustsHTTPS)
    }

    @discardableResult
    private func shell(_ command: String, timeout: Double = 12) async throws -> String {
        try await link.shell(command, timeout: timeout)
    }

    public func key(_ key: Key, times: Int = 1) async throws {
        let codes = Array(repeating: String(key.rawValue), count: max(1, times)).joined(separator: " ")
        try await link.typeInShell("input keyevent \(codes)")
    }

    public func status() async throws -> TvStatus {
        TvStatus(parsing: try await shell(TvStatus.script, timeout: 10))
    }

    // MARK: Playing

    public enum MediaAction: String, Sendable {
        case playPause = "play-pause", pause, next, previous, rewind, forward = "fast-forward"
    }

    public func media(_ action: MediaAction) async throws {
        try await shell("cmd media_session dispatch \(action.rawValue)")
    }

    /// Exact position and length of what is playing, or nil.
    public func progress() async throws -> Progress? { try await runHelper("info") }

    public func seek(to seconds: Int) async throws {
        if try await runHelper("seek \(max(0, seconds) * 1000)") == nil { throw TvError("Nothing is playing.") }
    }

    private func runHelper(_ arguments: String) async throws -> Progress? {
        guard let helper else { throw TvError("The seek helper is missing from this app.") }
        let jar = "/data/local/tmp/joodmedia-\(helper.version).jar"
        let command = "if [ -f \(jar) ]; then CLASSPATH=\(jar) app_process / JoodMedia \(arguments) 2>/dev/null; true; "
            + "else echo missing; fi"
        var output = try await shell(command, timeout: 15)
        if output == "missing" {
            try await shell("rm -f /data/local/tmp/joodmedia-*.jar")
            try await link.push(helper.jar, to: jar, timeout: 30)
            output = try await shell(command, timeout: 15)
        }
        let fields = (output.lines.last ?? "error\tThe TV gave no answer.").components(separatedBy: "\t")
        if fields[0] == "nothing" { return nil }
        if fields[0] == "error", fields.count > 1 { throw TvError(fields[1]) }
        guard fields.count >= 6, let position = Double(fields[2]), let duration = Double(fields[3]) else {
            throw TvError("Could not read the player.")
        }
        return Progress(package: fields[0], playing: fields[1] == "3", position: position / 1000,
                        duration: duration / 1000, canSeek: fields[4] == "1",
                        title: Data(base64Encoded: fields[5]).map { String(decoding: $0, as: UTF8.self) } ?? "")
    }

    public func setVolume(_ level: Int) async throws {
        try await shell("cmd media_session volume --show --stream 3 --set \(max(0, level))")
    }

    // MARK: Apps

    /// Apps with an icon, as [package: component]. TV entries win over phone ones.
    /// `hidden` gives only the hidden ones, which the TV leaves out otherwise.
    public func apps(hidden: Bool = false) async throws -> [String: String] {
        var found: [String: String] = [:]
        for category in ["LEANBACK_LAUNCHER", "LAUNCHER"] {
            let output = try await shell("cmd package query-activities --brief \(hidden ? "--query-flags 512 " : "")-a "
                                         + "android.intent.action.MAIN -c android.intent.category.\(category)")
            for line in output.lines {
                guard let match = line.firstMatch("^\\s*([\\w.]+)/([\\w.$]+)\\s*$"), found[match[1]] == nil else { continue }
                found[match[1]] = line.trimmed
            }
        }
        guard hidden else { return found }
        let off = try await turnedOff()
        return found.filter { off.contains($0.key) }
    }

    private func turnedOff() async throws -> Set<String> {
        Set(try await shell("pm list packages -d").allMatches("^package:(\\S+)").map { $0[1] })
    }

    /// Turn an app off: no icon and it can't open, but it keeps its data and sign-in.
    public func hide(_ package: String) async throws {
        let home = try await shell("cmd package resolve-activity --brief -a android.intent.action.MAIN "
                                   + "-c android.intent.category.HOME").lines.last?.trimmed ?? ""
        if Catalog.keepShown.contains(package) || home.hasPrefix(package + "/") {
            throw TvError("\(appName(package)) can't be hidden, because the TV needs it.")
        }
        try await turn(package, "disable-user --user 0", expected: "disabled-user", verb: "hide")
    }

    public func show(_ package: String) async throws {
        try await turn(package, "enable", expected: "enabled", verb: "show")
    }

    private func turn(_ package: String, _ command: String, expected: String, verb: String) async throws {
        let output = try await shell("pm \(command) \(package.shellQuoted) 2>&1 || true")
        if !output.contains("new state: \(expected)") {
            throw TvError("The TV did not \(verb) \(appName(package)): \(output.lines.last ?? "The TV gave no answer.")")
        }
    }

    public func launch(_ package: String) async throws {
        guard let component = try await apps()[package] else { throw await missing(package) }
        try await start("am start -n \(component.shellQuoted)")
    }

    /// Why an app didn't open.
    private func missing(_ package: String) async -> TvError {
        let hidden = (try? await turnedOff())?.contains(package) ?? false
        return TvError(hidden ? "\(appName(package)) is hidden on this TV. Show it first, in Apps."
                       : "\(appName(package)) is not installed on this TV.")
    }

    public func close(_ package: String) async throws {
        try await shell("am force-stop \(package.shellQuoted)")
    }

    @discardableResult
    private func start(_ command: String, timeout: Double = 15) async throws -> String {
        let output = try await shell("\(command) 2>&1 || true", timeout: timeout)
        // Android prints "Error type 3" first, and the reason on the next line.
        if let problem = output.lines.map(\.trimmed).last(where: { $0.hasPrefix("Error") }) {
            throw TvError(String(problem.dropFirst(5).drop { $0 == ":" || $0 == " " }))
        }
        return output
    }

    // MARK: Mirroring an iPhone

    public enum Receiver: Equatable, Sendable {
        case opened(String)  // The app that waits for the iPhone now
        case inStore  // None on this TV, so the Play Store shows one to install.
    }

    /// Opens the TV's AirPlay app, so that the TV is listed under Screen Mirroring on the iPhone.
    /// Nothing is installed unless someone chooses Install on the TV.
    public func openReceiver() async throws -> Receiver {
        let shown = try await apps()
        let found = Catalog.receivers.first { shown[$0] != nil }
        if found == nil {
            let off = try await turnedOff()
            if let hidden = Catalog.receivers.first(where: off.contains) { throw await missing(hidden) }
        }
        try await shell("input keyevent \(Key.wake.rawValue)")
        if let found, let component = shown[found] {
            try await start("am start -n \(component.shellQuoted)")
            return .opened(found)
        }
        try await start("am start -a android.intent.action.VIEW -d "
                        + "\("market://details?id=\(Catalog.airPlayReceiver)".shellQuoted) -p com.android.vending")
        return .inStore
    }

    // MARK: Links and typing

    /// YouTube links open in the YouTube app, everything else in the TV's default app.
    public func open(link: String) async throws {
        var link = link.trimmed
        if link.isEmpty { throw TvError("Enter or paste a link first.") }
        if !link.contains("://") { link = "https://" + link }
        let host = link.firstMatch("^[^:]+://(?:[^/?#@]*@)?([^/?#:]+)")?[1].lowercased() ?? ""
        let youtube = host == "youtu.be" || host == "youtube.com" || host.hasSuffix(".youtube.com")
        try await start("am start -a android.intent.action.VIEW -d \(link.shellQuoted)"
                        + (youtube ? " -p \(Catalog.youtube)" : ""))
    }

    public func searchYouTube(_ words: String) async throws {
        let words = words.trimmed
        if words.isEmpty { throw TvError("Type what to search for first.") }
        let plain = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~ ")
        let query = (words.addingPercentEncoding(withAllowedCharacters: plain) ?? "").replacingOccurrences(of: " ", with: "+")
        try await open(link: "https://www.youtube.com/results?search_query=" + query)
    }

    public func play(link: String, with player: Player) async throws {
        let link = link.trimmed
        guard link.firstMatch("^(?i)(https?|rtsp|rtmp)://[^/]") != nil else {
            throw TvError("Enter a full link that starts with http:// or https://.")
        }
        do {
            switch player {
            case .vlc: try await playInVLC(link)
            case .just: try await playInJust(link)
            }
        } catch let error as TvError where error.message.contains("does not exist")
            || error.message.contains("unable to resolve") {
            throw await missing(player.package)
        }
    }

    private func playInVLC(_ link: String) async throws {
        let output = try await start("am force-stop \(Catalog.vlc); sleep 1; am start -W -a android.intent.action.VIEW "
                                     + "-d \(link.shellQuoted) -t 'video/*' -p \(Catalog.vlc) --ez from_start true", timeout: 40)
        if !output.contains("Status: ok") { throw TvError("VLC did not open the link. Try again.") }
    }

    /// Just Player resumes where you stopped.
    private func playInJust(_ link: String) async throws {
        let path = link.prefix { $0 != "?" && $0 != "#" }.lowercased()
        if path.hasSuffix(".wmv") || path.hasSuffix(".wma") {
            throw TvError("Just Player can't play WMV or WMA files. Choose VLC for this one.")
        }
        if link.lowercased().hasPrefix("https://"), let url = URL(string: link), await !trustsHTTPS(url) {
            throw TvError("Just Player can't open this link, because the server's security certificate "
                          + "isn't trusted (it may be self-signed). Choose VLC for this one.")
        }
        // It saves your place when you leave it, so go Home before closing it in the middle of a video.
        let state = try await status().sessions[Catalog.just] ?? ""
        let leave = ["PLAYING", "PAUSED", "BUFFERING"].contains(state) ? "input keyevent 3; sleep 1; " : ""
        try await start("\(leave)am force-stop \(Catalog.just); am start -n \(Catalog.just)/.PlayerActivity "
                        + "-a android.intent.action.VIEW -d \(link.shellQuoted) -t 'video/*'")
    }

    /// ADB can only type plain English characters.
    public func type(_ text: String, enter: Bool = false) async throws {
        guard text.allSatisfy(\.isASCII) else {
            throw TvError("The TV can only receive English letters, numbers and symbols this way. "
                          + "For Arabic, use YouTube search.")
        }
        // `input text` turns "%s" into a space, so never send those two characters together.
        let pieces = text.replacingOccurrences(of: "\n", with: " ").replacingOccurrences(of: "%s", with: "%\0s")
        for piece in pieces.split(separator: "\0") { try await shell("input text \(String(piece).shellQuoted)") }
        if enter { try await shell("input keyevent \(Key.enter.rawValue)") }
    }

    // MARK: Power, sleep timer and scenes

    public func cancelTimer() async throws {
        try await shell("F=\(TvStatus.timerFile); if [ -f $F ]; then read P E < $F; "
                        + "grep -q \(TvStatus.timerMark) /proc/$P/cmdline 2>/dev/null && kill -- -$P; rm -f $F; fi; true")
    }

    /// Turn the TV off later. The timer runs on the TV, so this phone can leave.
    public func sleep(in minutes: Int) async throws {
        guard minutes > 0 else { throw TvError("The sleep timer needs at least one minute.") }
        try await cancelTimer()
        let seconds = minutes * 60, file = TvStatus.timerFile
        let job = "echo $$ $(($(date +%s) + \(seconds))) > \(file); sleep \(seconds); "
            + "rm -f \(file); input keyevent \(Key.sleep.rawValue)"
        try await shell("setsid nohup sh -c \(job.shellQuoted) \(TvStatus.timerMark) >/dev/null 2>&1 </dev/null &")
    }

    public func run(_ scene: TvScene) async throws {
        if scene.off == true {
            try await cancelTimer()
            try await media(.pause)
            try await key(.sleep)
            return
        }
        if scene.wake == true {
            try await key(.wake)
            try await Task.sleep(nanoseconds: 1_000_000_000)
        }
        if let volume = scene.volume { try await setVolume(volume) }
        if let link = scene.link, !link.isEmpty {
            try await open(link: link)
        } else if let app = scene.app, !app.isEmpty {
            try await launch(app)
        }
        if let minutes = scene.sleep, minutes > 0 { try await sleep(in: minutes) }
    }

    // MARK: The TV itself

    public func screenshot() async throws -> Data {
        let data = try await link.output(of: "exec:screencap -p", timeout: 20)
        guard let start = data.range(of: Data([0x89, 0x50, 0x4e, 0x47])) else {
            throw TvError("The TV did not return a picture.")
        }
        return Data(data[start.lowerBound...])
    }

    /// Close idle background apps. Returns the free memory before and after, in MB.
    public func freeMemory() async throws -> (before: Int, after: Int) {
        func available() async throws -> Int {
            let found = try await shell("cat /proc/meminfo").firstMatch("MemAvailable:\\s*(\\d+)")
            return (found.flatMap { Int($0[1]) } ?? 0) / 1024
        }
        let before = try await available()
        try await shell("am kill-all")
        try await Task.sleep(nanoseconds: 1_500_000_000)
        return (before, try await available())
    }

    public func restart() async throws { _ = try await link.output(of: "reboot:", timeout: 10) }

    /// Details to show, in order.
    public func info() async throws -> [(name: String, value: String)] {
        // Every answer has its own mark, because a TV may leave some of them out.
        let output = try await shell(
            "echo \"@@model $(getprop ro.product.manufacturer) $(getprop ro.product.model)\"; "
            + "echo \"@@android $(getprop ro.build.version.release)\"; echo \"@@screen $(wm size | tail -1)\"; "
            + "echo \"@@disk $(df -h /data | tail -1)\"; grep -E 'MemTotal|MemAvailable' /proc/meminfo; "
            + "echo \"@@uptime $(cat /proc/uptime)\"; ip -4 -o addr show scope global | head -1; true")
        func part(_ name: String) -> String { output.firstMatch("^@@\(name) (.*)$")?[1].trimmed ?? "" }
        func memory(_ name: String) -> Int? { output.firstMatch("\(name):\\s*(\\d+)").flatMap { Int($0[1]) }.map { $0 / 1024 } }
        let disk = part("disk").split(separator: " ")
        let screen = part("screen").components(separatedBy: ":").last ?? ""
        let uptime = Double(part("uptime").prefix { $0 != " " }).map { clock(Int($0)) } ?? ""
        var storage = "", ram = ""
        if disk.count > 4 { storage = "\(disk[3]) free of \(disk[1])" }
        if let free = memory("MemAvailable"), let total = memory("MemTotal") { ram = "\(free) MB free of \(total) MB" }
        let rows: [(String, String)] = [
            ("Model", part("model")), ("Android", part("android")), ("Screen", screen.trimmed), ("Storage", storage),
            ("Memory", ram), ("On for", uptime), ("IP address", output.firstMatch("inet ([\\d.]+)")?[1] ?? ""),
        ]
        return rows.map { ($0.0, $0.1.isEmpty ? "—" : $0.1) }
    }
}
