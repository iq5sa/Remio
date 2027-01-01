import SwiftUI
import UIKit

/// The same colors as the desktop app.
extension Color {
    static let ground = pair(0xeeeeee, 0x161618)
    static let card = pair(0xf7f7f7, 0x1d1d20)
    static let field = pair(0xffffff, 0x242427)
    static let hairline = pair(0xdadada, 0x303034)
    static let keyFill = pair(0xe1e1e1, 0x2a2a2e)
    static let keyDown = pair(0xc6c6c6, 0x46464c)
    static let ink = pair(0x2b2b2b, 0xf2f2f2)
    static let onInk = pair(0xffffff, 0x161618)
    static let quiet = pair(0x686868, 0xa3a3aa)
    static let powerRed = pair(0xe5281c, 0xff5a4d)
    static let errorRed = pair(0xb3261e, 0xff9b8f)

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

/// A flat cell with a symbol above its name, as at the top of the remote.
struct Cell: View {
    let symbol: String
    let name: String
    var ink = Color.ink
    var isOn = false
    let action: () -> Void

    var body: some View {
        Button {
            Haptic.tap()
            action()
        } label: {
            VStack(spacing: 5) {
                Image(systemName: symbol).font(.system(size: 20)).foregroundColor(ink).frame(height: 24)
                Text(name).font(.system(size: 12)).foregroundColor(.quiet).lineLimit(1).minimumScaleFactor(0.8)
            }
            .frame(maxWidth: .infinity, minHeight: 58)
            .contentShape(Rectangle())
        }
        .buttonStyle(CellStyle(isOn: isOn))
        .accessibilityLabel(name)
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }

    private struct CellStyle: ButtonStyle {
        let isOn: Bool
        func makeBody(configuration: Configuration) -> some View {
            configuration.label.background(configuration.isPressed || isOn ? Color.keyDown : .ground)
        }
    }
}

/// Cells in rows of three, with thin lines between them.
struct CellGrid<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 1), count: 3), spacing: 1) { content }
            .padding(.vertical, 1)
            .background(Color.hairline)
    }
}

struct PillButtonStyle: ButtonStyle {
    var strong = false
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.subheadline)
            .padding(.horizontal, 14)
            .frame(minHeight: 36)
            .foregroundColor(!isEnabled ? .quiet : strong ? .onInk : .ink)
            .background(Capsule().fill(!isEnabled ? Color.keyFill : strong ? .ink : configuration.isPressed ? .keyDown : .keyFill))
            .opacity(strong && configuration.isPressed ? 0.7 : 1)
    }
}
