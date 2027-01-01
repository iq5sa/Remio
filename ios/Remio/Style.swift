import SwiftUI
import UIKit

extension Color {
    static let ground = pair(0xf1f2f7, 0x0e0f14)
    static let card = pair(0xffffff, 0x1a1c24)
    static let keyFill = pair(0xffffff, 0x20222c)
    static let keyDown = pair(0xd9dde8, 0x3a3e4e)
    static let hairline = pair(0xdfe2eb, 0x2c2f3b)
    static let ink = pair(0x171a23, 0xf4f5f9)
    static let quiet = pair(0x5c6273, 0xa2a8ba)
    static let brand = pair(0x2f5fe0, 0x7ea2ff)
    static let powerRed = pair(0xd92d20, 0xff6b5e)
    static let online = pair(0x1a8f4b, 0x3ddc84)

    /// The colors of the app's icon.
    static let brandGradient = LinearGradient(colors: [Color(red: 0.18, green: 0.45, blue: 0.86), Color(red: 0.36, green: 0.26, blue: 0.70)],
                                              startPoint: .topLeading, endPoint: .bottomTrailing)

    private static func pair(_ light: UInt32, _ dark: UInt32) -> Color {
        Color(UIColor { traits in
            let hex = traits.userInterfaceStyle == .dark ? dark : light
            return UIColor(red: CGFloat(hex >> 16 & 255) / 255, green: CGFloat(hex >> 8 & 255) / 255,
                           blue: CGFloat(hex & 255) / 255, alpha: 1)
        })
    }
}

enum Haptic {
    private static let generator = UIImpactFeedbackGenerator(style: .light)
    static func tap() { generator.impactOccurred() }
}

/// Works at once when touched, like the keys of a real remote, and can repeat while held.
struct TouchKey<Area: Shape, Label: View>: View {
    let name: String
    var repeats = false
    let area: Area
    let action: () -> Void
    @ViewBuilder let label: (_ isDown: Bool) -> Label

    @GestureState private var isDown = false
    @State private var repeating: Task<Void, Never>?

    var body: some View {
        label(isDown)
            .contentShape(area)
            .gesture(DragGesture(minimumDistance: 0).updating($isDown) { _, down, _ in down = true })
            .onChange(of: isDown) { $0 ? begin() : end() }
            .onDisappear(perform: end)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(name)
            .accessibilityAddTraits(.isButton)
            .accessibilityAction { action() }
    }

    private func begin() {
        Haptic.tap()
        action()
        guard repeats else { return }
        repeating = Task { @MainActor in
            try? await Task.sleep(nanoseconds: 400_000_000)
            while !Task.isCancelled {
                action()
                try? await Task.sleep(nanoseconds: 160_000_000)
            }
        }
    }

    private func end() {
        repeating?.cancel()
        repeating = nil
    }
}

extension View {
    /// Lifts a key a little off the page.
    func raised() -> some View { shadow(color: .black.opacity(0.10), radius: 5, y: 2) }

    func cardStyle() -> some View {
        padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(Color.card))
    }

    /// The same header on every page.
    func pageStyle(_ title: String) -> some View {
        navigationTitle(title)
            .background(Color.ground.ignoresSafeArea())
            .toolbarBackground(Color.ground, for: .navigationBar)
    }
}

struct PillButtonStyle: ButtonStyle {
    var strong = false
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.subheadline.weight(.medium))
            .padding(.horizontal, 16)
            .frame(minHeight: 44)
            .foregroundColor(!isEnabled ? .quiet : strong ? .white : .ink)
            .background {
                if strong && isEnabled {
                    Capsule().fill(Color.brandGradient)
                } else {
                    Capsule().fill(configuration.isPressed ? Color.keyDown : .ground)
                }
            }
            .opacity(strong && configuration.isPressed ? 0.75 : 1)
    }
}

/// Shrinks a little while pressed, for tiles and cards.
struct TileButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? 0.95 : 1)
            .opacity(configuration.isPressed ? 0.8 : 1)
            .animation(.easeOut(duration: 0.12), value: configuration.isPressed)
    }
}

/// An app's first letter on its own color. The TV doesn't share its icons.
struct AppBadge: View {
    let package: String
    let name: String
    var size: CGFloat = 56

    private static let known: [String: UInt32] = [
        "com.netflix.ninja": 0xb20710, "com.google.android.youtube.tv": 0xd90000, "org.videolan.vlc": 0xc25a00,
        "com.google.android.youtube.tvmusic": 0xb3003c, "com.spotify.tv.android": 0x14833b, "com.plexapp.android": 0x946200,
        "com.amazon.amazonvideo.livingroom": 0x00739c, "com.disney.disneyplus": 0x113ccf, "org.xbmc.kodi": 0x0f78a0,
        "com.android.vending": 0x01794f, "com.brouken.player": 0x5b3fb5,
    ]
    private static let others: [UInt32] = [0x3b5bdb, 0x7048e8, 0xae3ec9, 0xc2255c, 0xb54708, 0x2b7a3c, 0x0b7285, 0x495057]

    private var color: Color {
        // Not hashValue, which changes every time the app starts.
        let sum = package.unicodeScalars.reduce(0) { ($0 &* 31 &+ Int($1.value)) & 0xffff }
        let hex = Self.known[package] ?? Self.others[sum % Self.others.count]
        return Color(red: Double(hex >> 16 & 255) / 255, green: Double(hex >> 8 & 255) / 255, blue: Double(hex & 255) / 255)
    }

    var body: some View {
        RoundedRectangle(cornerRadius: size * 0.26, style: .continuous).fill(color)
            .overlay(Text(name.prefix(1).uppercased()).font(.system(size: size * 0.46, weight: .bold, design: .rounded)).foregroundColor(.white))
            .frame(width: size, height: size)
            .accessibilityHidden(true)
    }
}
