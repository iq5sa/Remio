import RemioKit
import SwiftUI

struct RemoteView: View {
    @EnvironmentObject private var model: AppModel
    @Binding var page: Page
    @Binding var choosingTv: Bool
    @State private var showsNumbers = false

    var body: some View {
        GeometryReader { room in
            let small = room.size.height < 520, gap: CGFloat = small ? 10 : 16
            let lower: CGFloat = small ? 124 : 148
            let strip: CGFloat = model.favorites.isEmpty ? 0 : 44
            // The pad gets what the rest leaves, so that everything fits on an iPhone 8.
            let pad = min(room.size.width - 40, 320, max(150, room.size.height - 52 - lower - strip - gap * 4))
            VStack(spacing: 0) {
                header
                Spacer(minLength: gap)
                padArea(pad)
                Spacer(minLength: gap)
                keys(height: lower)
                if strip > 0 {
                    Spacer(minLength: gap)
                    favorites.frame(height: strip)
                }
                Spacer(minLength: gap)
            }
            .frame(width: room.size.width, height: room.size.height)
        }
        .background(Color.ground.ignoresSafeArea())
        #if DEBUG
        .onAppear { if Demo.page == "numbers" { showsNumbers = true } }
        #endif
    }

    // MARK: Parts

    private var header: some View {
        HStack {
            SmallKey(symbol: "power", name: "Power", ink: .powerRed) { model.togglePower() }
            Spacer()
            Button { choosingTv = true } label: {
                HStack(spacing: 8) {
                    Circle().fill(model.isOnline ? Color.online : .powerRed).frame(width: 8, height: 8)
                    Text(model.heading).font(.headline).foregroundColor(.ink).lineLimit(1)
                    Image(systemName: "chevron.down").font(.caption2.weight(.bold)).foregroundColor(.quiet)
                }
                .padding(.horizontal, 16)
                .frame(height: 44)
                .contentShape(Rectangle())
            }
            .accessibilityLabel("\(model.heading), \(model.isOnline ? "connected" : "not connected")")
            .accessibilityHint("Choose a TV")
            Spacer()
            SmallKey(symbol: "rectangle.on.rectangle", name: "Input source") { model.press(.source) }
        }
        .padding(.horizontal, 20)
        .frame(height: 52)
    }

    /// The ring, touchpad or numbers, with two small keys beside it at the top and two at the bottom.
    private func padArea(_ size: CGFloat) -> some View {
        ZStack {
            if showsNumbers {
                NumberPad().frame(width: size * 0.9, height: size)
            } else if model.settings.touchpad {
                Touchpad().frame(width: size * 0.9, height: size)
            } else {
                Ring().frame(width: size, height: size)
            }
            VStack {
                HStack {
                    SmallKey(symbol: "textformat.123", name: "Numbers", isOn: showsNumbers) { showsNumbers.toggle() }
                    Spacer()
                    SmallKey(symbol: "hand.draw", name: "Touchpad", isOn: model.settings.touchpad && !showsNumbers) {
                        model.settings.touchpad = showsNumbers || !model.settings.touchpad
                        showsNumbers = false
                    }
                }
                Spacer()
                HStack {
                    SmallKey(symbol: "list.bullet", name: "Menu") { model.press(.menu) }
                    Spacer()
                    SmallKey(symbol: "keyboard", name: "Type on the TV") { page = .send }
                }
            }
            .padding(.horizontal, 20)
        }
        .frame(height: size)
    }

    private func keys(height: CGFloat) -> some View {
        HStack(spacing: 14) {
            Rocker(name: "Volume", value: model.status?.volume == nil ? nil : "\(Int(model.volume))",
                   top: ("plus", "Volume up", .volumeUp), bottom: ("minus", "Volume down", .volumeDown))
            VStack(spacing: 10) {
                WideKey(symbol: "arrow.uturn.backward", name: "Back") { model.press(.back) }
                WideKey(symbol: "house.fill", name: "Home") { model.press(.home) }
            }
            VStack(spacing: 10) {
                WideKey(symbol: "speaker.slash.fill", name: model.status?.muted == true ? "Muted" : "Mute",
                        isOn: model.status?.muted == true) { model.press(.mute) }
                WideKey(symbol: "playpause.fill", name: "Play") { model.act { try await $0.media(.playPause) } }
            }
            Rocker(name: "Channel", top: ("chevron.up", "Channel up", .channelUp), bottom: ("chevron.down", "Channel down", .channelDown))
        }
        .frame(height: height)
        .padding(.horizontal, 20)
    }

    private var favorites: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 10) {
                ForEach(model.favorites, id: \.self) { package in
                    let name = model.settings.appName(package)
                    Button { model.launch(package) } label: {
                        HStack(spacing: 8) {
                            AppBadge(package: package, name: name, size: 28)
                            Text(name).font(.subheadline.weight(.medium)).foregroundColor(.ink)
                        }
                        .padding(.leading, 8)
                        .padding(.trailing, 14)
                        .frame(height: 44)
                        .background(Capsule().fill(Color.keyFill))
                    }
                    .buttonStyle(TileButtonStyle())
                    .accessibilityHint("Opens on the TV")
                }
            }
            .padding(.horizontal, 20)
        }
    }
}

// MARK: - Keys

private struct SmallKey: View {
    let symbol: String
    let name: String
    var ink = Color.ink
    var isOn = false
    let action: () -> Void

    var body: some View {
        TouchKey(name: name, area: Circle(), action: action) { isDown in
            ZStack {
                Circle().fill(isOn ? Color.brand : isDown ? .keyDown : .keyFill).raised()
                Image(systemName: symbol).font(.system(size: 17, weight: .semibold)).foregroundColor(isOn ? .ground : ink)
            }
            .frame(width: 46, height: 46)
        }
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }
}

private struct WideKey: View {
    let symbol: String
    let name: String
    var isOn = false
    let action: () -> Void

    var body: some View {
        TouchKey(name: name, area: Rectangle(), action: action) { isDown in
            VStack(spacing: 3) {
                Image(systemName: symbol).font(.system(size: 18, weight: .semibold)).frame(height: 22)
                Text(name).font(.system(size: 11, weight: .medium)).opacity(0.75).lineLimit(1)
            }
            .foregroundColor(isOn ? .ground : .ink)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(isOn ? Color.brand : isDown ? .keyDown : .keyFill).raised())
        }
    }
}

/// A tall key with two ends, such as volume up and down.
private struct Rocker: View {
    typealias End = (symbol: String, name: String, key: Key)
    @EnvironmentObject private var model: AppModel
    let name: String
    var value: String?
    let top: End, bottom: End

    var body: some View {
        VStack(spacing: 0) {
            half(top, .top)
            half(bottom, .bottom)
        }
        .overlay {
            VStack(spacing: 0) {
                if let value { Text(value).font(.system(size: 17, weight: .bold, design: .rounded)).foregroundColor(.ink) }
                Text(name).font(.system(size: 11, weight: .medium)).foregroundColor(.quiet)
            }
            .allowsHitTesting(false)
            .accessibilityHidden(true)
        }
        .clipShape(Capsule())
        .background(Capsule().fill(Color.keyFill).raised())
        .frame(width: 70)
    }

    private func half(_ end: End, _ edge: Alignment) -> some View {
        TouchKey(name: end.name, repeats: true, area: Rectangle(), action: { model.press(end.key) }) { isDown in
            (isDown ? Color.keyDown : .keyFill)
                .overlay(alignment: edge) {
                    Image(systemName: end.symbol).font(.system(size: 19, weight: .semibold)).foregroundColor(.ink).frame(height: 46)
                }
        }
    }
}

/// The big round key: four directions around OK.
private struct Ring: View {
    @EnvironmentObject private var model: AppModel

    private struct Part: Identifiable {
        let id: String, key: Key, angle: Double, x: CGFloat, y: CGFloat
    }

    private static let parts = [
        Part(id: "Up", key: .up, angle: -90, x: 0, y: -1), Part(id: "Right", key: .right, angle: 0, x: 1, y: 0),
        Part(id: "Down", key: .down, angle: 90, x: 0, y: 1), Part(id: "Left", key: .left, angle: 180, x: -1, y: 0),
    ]

    /// A quarter of the circle. OK lies on top of its point.
    private struct Quarter: Shape {
        let middle: Angle
        func path(in rect: CGRect) -> Path {
            let center = CGPoint(x: rect.midX, y: rect.midY)
            var path = Path()
            path.move(to: center)
            path.addArc(center: center, radius: min(rect.width, rect.height) / 2, startAngle: middle - .degrees(45),
                        endAngle: middle + .degrees(45), clockwise: false)
            path.closeSubpath()
            return path
        }
    }

    var body: some View {
        GeometryReader { room in
            let side = min(room.size.width, room.size.height), reach = side * 0.37
            ZStack {
                Circle().fill(Color.keyFill).raised()
                ForEach(Ring.parts) { part in
                    let quarter = Quarter(middle: .degrees(part.angle))
                    TouchKey(name: part.id, repeats: true, area: quarter, action: { model.press(part.key) }) { isDown in
                        quarter.fill(isDown ? Color.keyDown : .keyFill)
                            .overlay(Image(systemName: "chevron.\(part.id.lowercased())")
                                .font(.system(size: side * 0.08, weight: .bold)).foregroundColor(.ink)
                                .offset(x: part.x * reach, y: part.y * reach))
                    }
                }
                TouchKey(name: "OK", area: Circle(), action: { model.press(.ok) }) { isDown in
                    Circle().fill(Color.brandGradient)
                        .overlay(Circle().fill(Color.black.opacity(isDown ? 0.25 : 0)))
                        .overlay(Text("OK").font(.system(size: side * 0.1, weight: .bold, design: .rounded)).foregroundColor(.white))
                        .scaleEffect(isDown ? 0.96 : 1)
                }
                .frame(width: side * 0.42, height: side * 0.42)
                .padding(side * 0.03)
                .background(Circle().fill(Color.ground))
            }
            .frame(width: side, height: side)
            .position(x: room.size.width / 2, y: room.size.height / 2)
        }
    }
}

/// Tap = OK, swipe = one step, long swipe = several steps, hold = Back.
private struct Touchpad: View {
    @EnvironmentObject private var model: AppModel
    @State private var started: Date?

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: 32, style: .continuous)
        shape.fill(Color.keyFill).raised()
            .overlay {
                VStack(spacing: 8) {
                    Image(systemName: "hand.draw").font(.title2)
                    Text("Swipe to move\nTap for OK\nHold for Back").font(.footnote).multilineTextAlignment(.center)
                }
                .foregroundColor(.quiet)
            }
            .contentShape(shape)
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

    var body: some View {
        GeometryReader { room in
            let side = min((room.size.height - 24) / 4, (room.size.width - 24) / 3), step = (room.size.height - side) / 3
            ForEach(0..<10, id: \.self) { digit in
                let row = digit == 0 ? 3 : (digit - 1) / 3, column = digit == 0 ? 1 : (digit - 1) % 3
                TouchKey(name: "\(digit)", area: Circle(), action: { model.press(.digit(digit)) }) { isDown in
                    ZStack {
                        Circle().fill(isDown ? Color.keyDown : .keyFill).raised()
                        Text("\(digit)").font(.system(size: side * 0.42, weight: .semibold, design: .rounded)).foregroundColor(.ink)
                    }
                }
                .frame(width: side, height: side)
                .position(x: room.size.width / 2 + CGFloat(column - 1) * (side + 12), y: CGFloat(row) * step + side / 2)
            }
        }
    }
}
