#if DEBUG
import Foundation
import RemioKit

/// Start a debug build with REMIO_DEMO=remote, numbers, touchpad, player, connect, mirror, or a page, to see the screens without a TV.
enum Demo {
    static let page = ProcessInfo.processInfo.environment["REMIO_DEMO"]
}

struct DemoLink: TvLink {
    func typeInShell(_ line: String) async throws {}
    func push(_ data: Data, to path: String, timeout: Double) async throws {}
    func output(of service: String, timeout: Double) async throws -> Data { Data() }

    func shell(_ command: String, timeout: Double) async throws -> String {
        if command.contains("@@uptime'") {
            return """
            @@uptime
            5000.0 1
            @@power
             mWakefulness=Awake
            @@focus
              mCurrentFocus=Window{1 u0 com.google.android.youtube.tv/x}
            @@volume
               Max: 100
               streamVolume:15
            @@timer
            2640
            @@media
                  ownerPid=1
                  package=com.google.android.youtube.tv
                  active=true
                  state=PlaybackState {state=PLAYING(3), position=754000, speed=1.0, updated=5000000, actions=1
                  metadata: size=3, description=Big Buck Bunny, Blender, null
            """
        }
        if command.contains("JoodMedia") { return "com.google.android.youtube.tv\t3\t754000\t2100000\t1\tQQ==" }
        if command.contains("query-activities") {
            return ["com.netflix.ninja", "org.videolan.vlc", "com.google.android.youtube.tv", "com.android.vending",
                    "com.spotify.tv.android", "com.brouken.player",
                    "com.realtek.airplay2"].map { "  \($0)/.Main" }.joined(separator: "\n")
        }
        if command.contains("pm list packages -d") { return "package:com.spotify.tv.android" }
        if command.contains("@@model") {
            return """
            @@model Example TV
            @@android 14
            @@screen Physical size: 1920x1080
            @@disk /dev/x 12G 7G 5G 58% /data
            MemTotal: 3000000 kB
            MemAvailable: 1200000 kB
            @@uptime 5000.0 1
            inet 192.168.1.50/24
            """
        }
        return ""
    }
}
#endif
