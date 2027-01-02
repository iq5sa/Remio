import Foundation

public enum Key: Int, Sendable, CaseIterable {
    case home = 3, back = 4, up = 19, down = 20, left = 21, right = 22, ok = 23, volumeUp = 24, volumeDown = 25
    case power = 26, enter = 66, delete = 67, menu = 82, mute = 164
    case subtitles = 175, settings = 176, source = 178, assistant = 219, sleep = 223, wake = 224
    case num0 = 7, num1, num2, num3, num4, num5, num6, num7, num8, num9

    public static func digit(_ digit: Int) -> Key { Key(rawValue: 7 + min(max(digit, 0), 9)) ?? .num0 }
}

public enum Player: String, Codable, CaseIterable, Sendable {
    case vlc, just
    public var name: String { self == .vlc ? "VLC" : "Just Player" }
    public var package: String { self == .vlc ? Catalog.vlc : Catalog.just }
}

/// Several things in one press. The same fields as the desktop app.
public struct TvScene: Codable, Equatable, Sendable, Identifiable {
    public var id = UUID()
    public var name = ""
    public var off: Bool?
    public var wake: Bool?
    public var volume: Int?
    public var app: String?
    public var link: String?
    public var sleep: Int?

    private enum CodingKeys: String, CodingKey { case name, off, wake, volume, app, link, sleep }

    public init(name: String = "", off: Bool? = nil, wake: Bool? = nil, volume: Int? = nil, app: String? = nil,
                link: String? = nil, sleep: Int? = nil) {
        (self.name, self.off, self.wake, self.volume) = (name, off, wake, volume)
        (self.app, self.link, self.sleep) = (app, link, sleep)
    }

    public static let defaults = [
        TvScene(name: "Movie", wake: true, volume: 25, app: Catalog.vlc),
        TvScene(name: "YouTube", wake: true, volume: 15, app: Catalog.youtube),
        TvScene(name: "Bedtime", volume: 8, sleep: 45),
        TvScene(name: "TV off", off: true),
    ]
}

public enum Catalog {
    public static let vlc = "org.videolan.vlc"
    public static let just = "com.brouken.player"
    public static let youtube = "com.google.android.youtube.tv"

    /// Lets iPhones mirror to TVs that can't do it themselves. From the Play Store.
    public static let airPlayReceiver = "io.github.jqssun.airplay"
    /// Apps that show an iPhone's screen, the TV's own one first.
    static let receivers = ["com.realtek.airplay2", airPlayReceiver]

    /// Hiding these can make the TV hard to use.
    static let keepShown: Set = ["com.android.tv.settings", "com.android.settings", "com.android.vending",
                                 "com.google.android.gms", "com.realtek.tv"]

    /// Suggested as favorites until you choose your own.
    public static let suggested = [youtube, "com.netflix.ninja", vlc, "net.mbc.shahidTV",
                                   "com.google.android.youtube.tvmusic", "com.realtek.tv"]

    static let names = [
        vlc: "VLC", just: "Just Player", youtube: "YouTube",
        "com.google.android.youtube.tvmusic": "YouTube Music",
        "com.netflix.ninja": "Netflix",
        "com.amazon.amazonvideo.livingroom": "Prime Video",
        "com.disney.disneyplus": "Disney+",
        "com.wbd.stream": "Max", "com.hbo.hbonow": "HBO Max",
        "com.spotify.tv.android": "Spotify",
        "com.plexapp.android": "Plex", "org.xbmc.kodi": "Kodi",
        "org.jellyfin.androidtv": "Jellyfin",
        "net.mbc.shahidTV": "Shahid", "net.mbc.shahid": "Shahid",
        "com.android.vending": "Play Store",
        "com.android.tv.settings": "Settings",
        "com.google.android.play.games": "Play Games",
        "com.google.android.apps.tv.launcherx": "Home screen",
        "com.realtek.tv": "Live TV",
        "com.realtek.airplay2": "AirPlay",
        airPlayReceiver: "AirPlay Receiver",
        "com.tcl.browser": "Browser",
        "com.creative.fastscreen.tv": "Fast Screen",
        "com.apps.usbmediaplayer": "USB Media Player",
        "com.apps.function.audiolink": "Audio Link",
        "com.apps.tvmanager": "TV Manager",
        "com.apps.ota": "System Update",
        "com.mk.tv.timeclock": "Time Clock",
    ]

    /// A readable name: the known one, or for example "to.sflix.app" -> "Sflix".
    public static func name(of package: String) -> String {
        if let known = names[package] { return known }
        let skip: Set = ["com", "org", "net", "info", "to", "io", "tv", "app", "apps", "android",
                         "google", "biz", "main", "co", "me"]
        let parts = package.split(separator: ".").filter { !skip.contains($0.lowercased()) }
        let name = parts.suffix(2).map { $0.prefix(1).uppercased() + $0.dropFirst() }.joined(separator: " ")
        return name.isEmpty ? package : name
    }
}
