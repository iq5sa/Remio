import SwiftUI
import UIKit

/// Big blocks in different colors on a warm page.
extension Color {
    static let ground = pair(0xf4f1ea, 0x0f1014)
    static let card = pair(0xffffff, 0x1f2129)
    static let slab = pair(0x15171d, 0x2a2d38)  // The dark blocks: the pad and the player. Always with white on top.
    static let keyDown = Color.gray.opacity(0.35)
    static let hairline = pair(0xe2ddd1, 0x343743)
    static let ink = pair(0x15171d, 0xf5f4f0)
    static let quiet = pair(0x5b5d66, 0xaeb1bd)
    static let brand = pair(0x3b4fd8, 0xa9b8ff)
    static let strong = pair(0x15171d, 0xf5f4f0)  // Whatever is switched on
    static let onStrong = pair(0xffffff, 0x15171d)
    static let sun = pair(0xffd84a, 0xffd84a)
    static let onSun = pair(0x15171d, 0x15171d)
    static let coral = pair(0xe5402f, 0xe5402f)
    static let powerRed = pair(0xc9281a, 0xff8a7e)
    static let online = pair(0x14803f, 0x4fdc8c)
    static let sky = pair(0xdfe7ff, 0x2a3a6e)
    static let peach = pair(0xffe7c7, 0x5f4420)
    static let mint = pair(0xd6f5df, 0x1f5235)
    static let lilac = pair(0xf3dcff, 0x4f3069)

    /// For tiles that take turns.
    static let blocks: [Color] = [.sky, .peach, .mint, .lilac]

    private static func pair(_ light: UInt32, _ dark: UInt32) -> Color {
        Color(UIColor { traits in
            let hex = traits.userInterfaceStyle == .dark ? dark : light
            return UIColor(red: CGFloat(hex >> 16 & 255) / 255, green: CGFloat(hex >> 8 & 255) / 255,
                           blue: CGFloat(hex & 255) / 255, alpha: 1)
        })
    }
}

/// The shape of every block.
struct Block: View {
    var color = Color.card
    var radius: CGFloat = 24
    var isDown = false

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: radius, style: .continuous)
        shape.fill(color).overlay(shape.fill(isDown ? Color.keyDown : .clear))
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
    func cardStyle(_ color: Color = .card) -> some View {
        padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Block(color: color))
    }

    /// The same header on every page, and room for the tabs.
    func pageStyle(_ title: String) -> some View {
        navigationTitle(title)
            .safeAreaInset(edge: .bottom, spacing: 0) { Color.clear.frame(height: Dock.room) }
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
            .foregroundColor(!isEnabled ? .quiet : strong ? .onStrong : .ink)
            .background(Capsule().fill(strong && isEnabled ? Color.strong : configuration.isPressed ? .keyDown : .ground))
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
        RoundedRectangle(cornerRadius: size * 0.32, style: .continuous).fill(color)
            .overlay(Text(name.prefix(1).uppercased()).font(.system(size: size * 0.46, weight: .bold, design: .rounded)).foregroundColor(.white))
            .frame(width: size, height: size)
            .accessibilityHidden(true)
    }
}
