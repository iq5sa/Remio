import RemioKit
import SwiftUI

struct SavedTv: Codable, Equatable, Identifiable {
    var name: String
    var address: String
    var id: String { address }
}

enum Look: String, Codable, CaseIterable {
    case system, light, dark
    var name: String { self == .system ? "Same as iPhone" : rawValue.capitalized }
    var scheme: ColorScheme? { self == .system ? nil : self == .dark ? .dark : .light }
}

/// Everything the app remembers.
struct Settings: Codable, Equatable {
    var devices: [SavedTv] = []
    var lastDevice = ""
    var favorites: [String]?
    var appNames: [String: String] = [:]
    var scenes = TvScene.defaults
    var player = Player.vlc
    var look = Look.system
    var touchpad = false

    private static let key = "settings"

    static func load() -> Settings {
        UserDefaults.standard.data(forKey: key).flatMap { try? JSONDecoder().decode(Settings.self, from: $0) } ?? Settings()
    }

    func save() {
        if let data = try? JSONEncoder().encode(self) { UserDefaults.standard.set(data, forKey: Self.key) }
    }

    func appName(_ package: String) -> String { appNames[package] ?? Catalog.name(of: package) }
}
