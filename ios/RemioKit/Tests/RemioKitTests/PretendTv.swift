import Foundation
@testable import RemioKit

/// Answers shell commands like a TV, so no test ever reaches a real one.
final class PretendTv: TvLink, @unchecked Sendable {
    static let home = "com.google.android.apps.tv.launcherx"
    static let icons = ["com.netflix.ninja": ".Main", Catalog.vlc: ".Start", "to.sflix.app": ".Main",
                        Catalog.just: ".PlayerActivity", "com.android.tv.settings": ".Main",
                        home: ".home.HomeActivity", "com.example.off": ".Main"]

    private let lock = NSLock()
    private var log: [String] = []
    var off: Set = ["com.example.off", "com.example.noicon"]
    var added: [String: String] = [:]  // More apps, as [package: activity]
    var app = home, state = "", refusal = "", vlcReply = "Starting: Intent\nStatus: ok"
    var helperReplies: [String] = []
    var pushed: [String] = []
    var files: [String: Data] = [:]

    var commands: [String] { lock.withLock { log } }

    func typeInShell(_ line: String) async throws { lock.withLock { log.append("KEYS " + line) } }
    func push(_ data: Data, to path: String, timeout: Double) async throws { lock.withLock { files[path] = data } }
    func output(of service: String, timeout: Double) async throws -> Data { files[service] ?? Data() }

    func shell(_ command: String, timeout: Double) async throws -> String {
        lock.withLock {
            if command.contains("@@uptime'") { return report }
            log.append(command)
            if command.contains("JoodMedia") { return helperReplies.isEmpty ? "nothing" : helperReplies.removeFirst() }
            if command.contains("query-activities") {
                return Self.icons.merging(added) { $1 }.filter { !off.contains($0.key) || command.contains("--query-flags 512") }
                    .map { "  \($0.key)/\($0.value)" }.sorted().joined(separator: "\n")
            }
            if command.contains("pm list packages -d") { return off.sorted().map { "package:" + $0 }.joined(separator: "\n") }
            if command.contains("resolve-activity") { return "priority=0\n\(Self.home)/.home.HomeActivity" }
            if let change = command.firstMatch("^pm (disable-user --user 0|enable) (\\S+)") {
                if !refusal.isEmpty { return refusal }
                let hide = change[1] != "enable"
                if hide { off.insert(change[2]) } else { off.remove(change[2]) }
                return "Package \(change[2]) new state: \(hide ? "disabled-user" : "enabled")"
            }
            if command.contains("am start"), command.contains(Catalog.just), off.contains(Catalog.just) {
                return "Starting: Intent\nError type 3\nError: Activity class {x} does not exist."
            }
            if command.contains("am start"), command.contains(Catalog.vlc) { return vlcReply }
            return "Starting: Intent"
        }
    }

    var report: String {
        let number = TvStatus.states.first { $0.value == state }?.key ?? 0
        let session = state.isEmpty ? "" : """
              ownerPid=1
              package=\(Catalog.just)
              active=true
              state=PlaybackState {state=\(state)(\(number)), position=70522, buffered position=1, speed=1.0, updated=90000, actions=7
              metadata: size=3, description=A film, Someone, null

        """
        return """
        @@uptime
        100 1
        @@power
         mWakefulness=Awake
        @@focus
          mCurrentFocus=Window{1 u0 \(app)/x}
        @@volume
        - STREAM_MUSIC:
           Muted: false
           Max: 60
           streamVolume:12
        @@timer
        90
        @@media
        head
        \(session)      ownerPid=9
              package=\(Catalog.vlc)
              active=false
              state=PlaybackState {state=STOPPED(1), position=0, speed=1.0, updated=1
        """
    }
}
