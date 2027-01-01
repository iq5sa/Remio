import SwiftUI
import UIKit

/// Glass over a purple and blue glow.
extension Color {
    static let ground = pair(0xece8fb, 0x150f2e)
    static let solid = pair(0xffffff, 0x2b2152)  // For messages, which lie over other things
    static let card = pair(0xffffff, 0xffffff, 0.62, 0.12)
    static let keyTop = pair(0xffffff, 0xffffff, 0.85, 0.22)
    static let keyBottom = pair(0xffffff, 0xffffff, 0.50, 0.08)
    static let keyDown = pair(0x4b2fc4, 0xffffff, 0.22, 0.36)
    static let hairline = pair(0xffffff, 0xffffff, 0.95, 0.24)
    static let track = pair(0x1d1440, 0xffffff, 0.14, 0.22)
    static let ink = pair(0x1d1440, 0xffffff)
    static let quiet = pair(0x554c78, 0xffffff, 1, 0.74)
    static let brand = pair(0x4b2fc4, 0xd3c8ff)
    static let strong = pair(0x4b2fc4, 0xffffff)  // OK, play and whatever is switched on
    static let onStrong = pair(0xffffff, 0x2a1a6b)
    static let powerRed = pair(0xc9241a, 0xff9d94)
    static let online = pair(0x12703a, 0x6ff0a8)
    static let glowPurple = pair(0xb79bff, 0x7a3cff, 0.75, 0.85)
    static let glowBlue = pair(0x86cdf5, 0x0a8fd8, 0.75, 0.75)

    private static func pair(_ light: UInt32, _ dark: UInt32, _ lightAlpha: CGFloat = 1, _ darkAlpha: CGFloat = 1) -> Color {
        Color(UIColor { traits in
            let isDark = traits.userInterfaceStyle == .dark, hex = isDark ? dark : light
            return UIColor(red: CGFloat(hex >> 16 & 255) / 255, green: CGFloat(hex >> 8 & 255) / 255,
                           blue: CGFloat(hex & 255) / 255, alpha: isDark ? darkAlpha : lightAlpha)
        })
    }
}

/// The glow behind every page.
struct Glow: View {
    var body: some View {
        GeometryReader { room in
            let size = max(room.size.width, room.size.height) * 0.9
            ZStack {
                Color.ground
                spot(.glowPurple, size).position(x: room.size.width * 0.95, y: room.size.height * 0.12)
                spot(.glowBlue, size).position(x: room.size.width * 0.05, y: room.size.height * 0.90)
            }
        }
        .clipped()
        .ignoresSafeArea()
        .accessibilityHidden(true)
    }

    /// A gradient looks like a blur here, and is much easier to draw.
    private func spot(_ color: Color, _ size: CGFloat) -> some View {
        Circle().fill(RadialGradient(colors: [color, color.opacity(0)], center: .center, startRadius: 0, endRadius: size / 2))
            .frame(width: size, height: size)
    }
}

/// A see-through key with a bright edge.
struct Glass<Outline: InsettableShape>: View {
    let outline: Outline
    var isDown = false
    var isOn = false

    var body: some View {
        ZStack {
            if isOn {
                outline.fill(Color.strong)
            } else {
                outline.fill(LinearGradient(colors: [.keyTop, .keyBottom], startPoint: .topLeading, endPoint: .bottomTrailing))
            }
            if isDown { outline.fill(Color.keyDown) }
            outline.strokeBorder(Color.hairline, lineWidth: 1)
        }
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
    func cardStyle() -> some View {
        padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Glass(outline: RoundedRectangle(cornerRadius: 24, style: .continuous)))
    }

    /// The same header on every page, and room for the tabs.
    func pageStyle(_ title: String) -> some View {
        navigationTitle(title)
            .safeAreaInset(edge: .bottom, spacing: 0) { Color.clear.frame(height: Dock.room) }
            .background(Glow())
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
            .foregroundColor(!isEnabled ? .quiet : strong ? .onStrong : .ink)
            .background(Glass(outline: Capsule(), isDown: configuration.isPressed, isOn: strong && isEnabled))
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
