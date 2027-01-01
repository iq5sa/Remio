import RemioKit
import SwiftUI

struct RemoteView: View {
    @EnvironmentObject private var model: AppModel
    @Binding var page: Page
    @Binding var choosingTv: Bool
    let openPlayer: () -> Void
    @State private var showsNumbers = false
    private let space: CGFloat = 10

    var body: some View {
        GeometryReader { room in
            let column = max(0, (room.size.width - 40 - space * 3) / 4)
            let strip: CGFloat = model.favorites.isEmpty || room.size.height < 540 ? 0 : 54
            // The pad gets what the other blocks leave, so that everything fits on an iPhone 8.
            let pad = min(290, max(150, room.size.height - 56 - 68 - 44 - 72 - strip - space * 3 - 26))
            VStack(spacing: 0) {
                header
                Spacer(minLength: 6)
                VStack(spacing: space) {
                    HStack(spacing: space) {
                        padArea.frame(width: column * 3 + space * 2)
                        VolumeKey().frame(width: column)
                    }
                    .frame(height: pad)
                    tiles.frame(height: 68)
                    smallKeys.frame(height: 44)
                    PlayerCard(open: openPlayer).frame(height: 72)
                }
                .padding(.horizontal, 20)
                Spacer(minLength: 10)
                if strip > 0 {
                    favorites.frame(height: strip)
                    Spacer(minLength: 10)
                }
            }
            .frame(width: room.size.width, height: room.size.height)
        }
        .background(Color.ground.ignoresSafeArea())
        #if DEBUG
        .onAppear { if Demo.page == "numbers" { showsNumbers = true } }
        #endif
    }

    // MARK: Parts

    private var subtitle: String {
        guard model.isOnline else { return "Not connected" }
        guard model.isPlaying, let media = model.status?.media else { return "Connected" }
        return "\(model.settings.appName(media.package)) is playing"
    }

    private var header: some View {
        HStack(spacing: 12) {
            Button { choosingTv = true } label: {
                VStack(alignment: .leading, spacing: 1) {
                    HStack(spacing: 7) {
                        Text(model.heading).font(.system(size: 27, weight: .bold)).foregroundColor(.ink).lineLimit(1).minimumScaleFactor(0.7)
                        Image(systemName: "chevron.down").font(.footnote.weight(.bold)).foregroundColor(.quiet)
                    }
                    HStack(spacing: 6) {
                        Circle().fill(model.isOnline ? Color.online : .powerRed).frame(width: 7, height: 7)
                        Text(subtitle).font(.footnote).foregroundColor(.quiet).lineLimit(1)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .accessibilityLabel("\(model.heading), \(subtitle)")
            .accessibilityHint("Choose a TV")
            TouchKey(name: "Power", area: Circle(), action: { model.togglePower() }) { isDown in
                Image(systemName: "power").font(.system(size: 20, weight: .bold)).foregroundColor(.white)
                    .frame(width: 48, height: 48)
                    .background(Block(color: .coral, radius: 24, isDown: isDown))
            }
        }
        .padding(.horizontal, 20)
        .frame(height: 56)
    }

    @ViewBuilder private var padArea: some View {
        if showsNumbers {
            NumberPad()
        } else if model.settings.touchpad {
            Touchpad()
        } else {
            ArrowPad()
        }
    }

    private var tiles: some View {
        HStack(spacing: space) {
            Tile(symbol: "arrow.uturn.backward", name: "Back", color: .sky) { model.press(.back) }
            Tile(symbol: "house.fill", name: "Home", color: .peach) { model.press(.home) }
            Tile(symbol: "speaker.slash.fill", name: model.status?.muted == true ? "Muted" : "Mute", color: .mint,
                 isOn: model.status?.muted == true) { model.press(.mute) }
            Tile(symbol: "keyboard.fill", name: "Type", color: .lilac) { page = .send }
        }
    }

    private var smallKeys: some View {
        HStack(spacing: 8) {
            SmallKey(name: "Channel down", text: "CH\u{2212}", repeats: true) { model.press(.channelDown) }
            SmallKey(name: "Channel up", text: "CH+", repeats: true) { model.press(.channelUp) }
            SmallKey(name: "Menu", symbol: "line.3.horizontal") { model.press(.menu) }
            SmallKey(name: "Numbers", text: "123", isOn: showsNumbers) { showsNumbers.toggle() }
            SmallKey(name: "Touchpad", symbol: "hand.draw.fill", isOn: model.settings.touchpad && !showsNumbers) {
                model.settings.touchpad = showsNumbers || !model.settings.touchpad
                showsNumbers = false
            }
            SmallKey(name: "Input source", symbol: "rectangle.on.rectangle") { model.press(.source) }
        }
    }

    private var favorites: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 12) {
                ForEach(model.favorites, id: \.self) { package in
                    let name = model.settings.appName(package)
                    Button { model.launch(package) } label: { AppBadge(package: package, name: name, size: 54) }
                        .buttonStyle(TileButtonStyle())
                        .accessibilityLabel(name)
                        .accessibilityHint("Opens on the TV")
                }
            }
            .padding(.horizontal, 20)
        }
    }
}

// MARK: - Keys

private struct Tile: View {
    let symbol: String
    let name: String
    let color: Color
    var isOn = false
    let action: () -> Void

    var body: some View {
        TouchKey(name: name, area: Rectangle(), action: action) { isDown in
            VStack(spacing: 4) {
                Image(systemName: symbol).font(.system(size: 19, weight: .semibold)).frame(height: 24)
                Text(name).font(.system(size: 12, weight: .medium)).lineLimit(1)
            }
            .foregroundColor(isOn ? .onStrong : .ink)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Block(color: isOn ? .strong : color, isDown: isDown))
        }
    }
}

private struct SmallKey: View {
    let name: String
    var symbol = ""
    var text = ""
    var isOn = false
    var repeats = false
    let action: () -> Void

    var body: some View {
        TouchKey(name: name, repeats: repeats, area: Rectangle(), action: action) { isDown in
            Group {
                if symbol.isEmpty {
                    Text(text).font(.system(size: 14, weight: .bold, design: .rounded))
                } else {
                    Image(systemName: symbol).font(.system(size: 16, weight: .semibold))
                }
            }
            .foregroundColor(isOn ? .onStrong : .ink)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Block(color: isOn ? .strong : .card, radius: 16, isDown: isDown))
        }
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }
}

/// The tall key: louder at the top, quieter at the bottom.
private struct VolumeKey: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(spacing: 0) {
            half("plus", "Volume up", .volumeUp, .top)
            half("minus", "Volume down", .volumeDown, .bottom)
        }
        .overlay {
            VStack(spacing: 0) {
                if model.status?.volume != nil {
                    Text("\(Int(model.volume))").font(.system(size: 26, weight: .bold, design: .rounded)).foregroundColor(.ink)
                }
                Text("Volume").font(.system(size: 12, weight: .medium)).foregroundColor(.quiet)
            }
            .allowsHitTesting(false)
            .accessibilityHidden(true)
        }
        .background(Color.card)
        .clipShape(RoundedRectangle(cornerRadius: 32, style: .continuous))
    }

    private func half(_ symbol: String, _ name: String, _ key: Key, _ edge: Alignment) -> some View {
        TouchKey(name: name, repeats: true, area: Rectangle(), action: { model.press(key) }) { isDown in
            (isDown ? Color.keyDown : .clear)
                .overlay(alignment: edge) {
                    Image(systemName: symbol).font(.system(size: 24, weight: .semibold)).foregroundColor(.ink).frame(height: 64)
                }
        }
    }
}

/// The big dark block: four directions around OK.
private struct ArrowPad: View {
    @EnvironmentObject private var model: AppModel

    private struct Part: Identifiable {
        let id: String, key: Key, edge: Alignment
    }

    private static let parts = [
        Part(id: "Up", key: .up, edge: .top), Part(id: "Right", key: .right, edge: .trailing),
        Part(id: "Down", key: .down, edge: .bottom), Part(id: "Left", key: .left, edge: .leading),
    ]

    /// From the middle to the two corners of one side. OK lies on top of the middle.
    private struct Side: Shape {
        let edge: Alignment
        func path(in rect: CGRect) -> Path {
            let topLeft = CGPoint(x: rect.minX, y: rect.minY), topRight = CGPoint(x: rect.maxX, y: rect.minY)
            let bottomLeft = CGPoint(x: rect.minX, y: rect.maxY), bottomRight = CGPoint(x: rect.maxX, y: rect.maxY)
            var path = Path()
            path.move(to: CGPoint(x: rect.midX, y: rect.midY))
            switch edge {
            case .top: path.addLines([topLeft, topRight])
            case .trailing: path.addLines([topRight, bottomRight])
            case .bottom: path.addLines([bottomRight, bottomLeft])
            default: path.addLines([bottomLeft, topLeft])
            }
            path.closeSubpath()
            return path
        }
    }

    var body: some View {
        GeometryReader { room in
            let ok = min(room.size.width, room.size.height) * 0.4
            ZStack {
                ForEach(ArrowPad.parts) { part in
                    let side = Side(edge: part.edge)
                    TouchKey(name: part.id, repeats: true, area: side, action: { model.press(part.key) }) { isDown in
                        side.fill(isDown ? Color.white.opacity(0.18) : .clear)
                            .overlay(alignment: part.edge) {
                                Image(systemName: "chevron.\(part.id.lowercased())")
                                    .font(.system(size: 24, weight: .bold)).foregroundColor(.white).frame(width: 60, height: 60)
                            }
                    }
                }
                TouchKey(name: "OK", area: Rectangle(), action: { model.press(.ok) }) { isDown in
                    Text("OK").font(.system(size: ok * 0.24, weight: .heavy, design: .rounded)).foregroundColor(.onSun)
                        .frame(width: ok, height: ok)
                        .background(Block(color: .sun, radius: ok * 0.32, isDown: isDown))
                        .scaleEffect(isDown ? 0.95 : 1)
                }
                .frame(width: ok, height: ok)
            }
            .frame(width: room.size.width, height: room.size.height)
        }
        .background(Color.slab)
        .clipShape(RoundedRectangle(cornerRadius: 34, style: .continuous))
    }
}

/// Tap = OK, swipe = one step, long swipe = several steps, hold = Back.
private struct Touchpad: View {
    @EnvironmentObject private var model: AppModel
    @State private var started: Date?

    var body: some View {
        Block(color: .slab, radius: 34)
            .overlay {
                VStack(spacing: 10) {
                    Image(systemName: "hand.draw.fill").font(.title2).foregroundColor(.sun)
                    Text("Swipe to move\nTap for OK\nHold for Back").font(.footnote).multilineTextAlignment(.center)
                        .foregroundColor(.white.opacity(0.8))
                }
            }
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 0)
                .onChanged { if started == nil { started = $0.time } }
                .onEnded { finish($0) })
            .accessibilityElement()
            .accessibilityLabel("Touchpad")
            .accessibilityAction { model.press(.ok) }
            .accessibilityAction(named: "Up") { model.press(.up) }
            .accessibilityAction(named: "Down") { model.press(.down) }
            .accessibilityAction(named: "Left") { model.press(.left) }
            .accessibilityAction(named: "Right") { model.press(.right) }
            .accessibilityAction(named: "Back") { model.press(.back) }
    }

    private func finish(_ drag: DragGesture.Value) {
        let held = started.map { drag.time.timeIntervalSince($0) } ?? 0, move = drag.translation
        started = nil
        Haptic.tap()
        let distance = max(abs(move.width), abs(move.height))
        if distance < 20 { return model.press(held > 0.5 ? .back : .ok) }
        let key: Key = abs(move.width) > abs(move.height) ? (move.width > 0 ? .right : .left) : (move.height > 0 ? .down : .up)
        model.press(key, times: min(4, 1 + Int(distance / 90)))
    }
}

private struct NumberPad: View {
    @EnvironmentObject private var model: AppModel
    private let rows: [[Int?]] = [[1, 2, 3], [4, 5, 6], [7, 8, 9], [nil, 0, nil]]

    var body: some View {
        VStack(spacing: 7) {
            ForEach(rows.indices, id: \.self) { row in
                HStack(spacing: 7) {
                    ForEach(0..<3, id: \.self) { column in
                        if let digit = rows[row][column] { key(digit) } else { Color.clear }
                    }
                }
            }
        }
        .padding(12)
        .background(Block(color: .slab, radius: 34))
    }

    private func key(_ digit: Int) -> some View {
        TouchKey(name: "\(digit)", area: Rectangle(), action: { model.press(.digit(digit)) }) { isDown in
            Text("\(digit)").font(.system(size: 24, weight: .bold, design: .rounded)).foregroundColor(.white)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Block(color: .white.opacity(0.13), radius: 20, isDown: isDown))
        }
    }
}
