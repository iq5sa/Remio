import RemioKit
import SwiftUI

struct RemoteView: View {
    @EnvironmentObject private var model: AppModel
    @Binding var pages: [Page]
    @State private var showsNumbers = false

    var body: some View {
        GeometryReader { room in
            VStack(spacing: 6) {
                CellGrid {
                    Cell(symbol: "power", name: "Power", ink: .powerRed) { model.togglePower() }
                    Cell(symbol: "rectangle.on.rectangle", name: "Input source") { model.press(.source) }
                    Cell(symbol: "square.grid.2x2", name: "Apps") { pages = [.apps] }
                    Cell(symbol: "list.bullet", name: "Menu") { model.press(.menu) }
                    Cell(symbol: "textformat.123", name: "Numbers", isOn: showsNumbers) { showsNumbers.toggle() }
                    Cell(symbol: "arrow.uturn.backward", name: "Back") { model.press(.back) }
                }
                RemoteKeys(pages: $pages, showsNumbers: showsNumbers)
                if room.size.height >= 530, !model.favorites.isEmpty {  // On a small iPhone the keys need the room.
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 7) {
                            ForEach(model.favorites, id: \.self) { package in
                                Button(model.settings.appName(package)) { model.launch(package) }
                            }
                        }
                        .padding(.horizontal, 12)
                    }
                    .buttonStyle(PillButtonStyle())
                }
            }
            .padding(.bottom, 8)
        }
        .background(Color.ground.ignoresSafeArea())
        #if DEBUG
        .onAppear { if Demo.page == "numbers" { showsNumbers = true } }
        #endif
    }
}

/// The keys at the places of the desktop's drawing, growing and shrinking with the screen.
private struct RemoteKeys: View {
    @EnvironmentObject private var model: AppModel
    @Binding var pages: [Page]
    let showsNumbers: Bool

    private static let drawing = CGSize(width: 506, height: 612)

    var body: some View {
        GeometryReader { room in
            let size = room.size, scale = min(size.width / Self.drawing.width, size.height / Self.drawing.height, 1.25)
            let apart = min(size.width / Self.drawing.width, scale * 1.35)
            let top = (size.height - Self.drawing.height * scale) / 2
            let place = { (x: CGFloat, y: CGFloat, width: CGFloat, height: CGFloat) -> Place in
                Place(size: CGSize(width: width * scale, height: height * scale),
                      center: CGPoint(x: size.width / 2 + (x + width / 2 - Self.drawing.width / 2) * apart,
                                      y: top + (y + height / 2) * scale))
            }
            ZStack {
                TallKey(name: "Channel", top: ("chevron.up", "Channel up", .channelUp),
                        bottom: ("chevron.down", "Channel down", .channelDown))
                    .modifier(place(36, 27, 97, 238))
                TallKey(name: "Volume", value: model.status?.volume == nil ? nil : "\(Int(model.volume))",
                        top: ("plus", "Volume up", .volumeUp), bottom: ("minus", "Volume down", .volumeDown))
                    .modifier(place(373, 27, 97, 238))
                RoundKey(symbol: "house", name: "Home") { model.press(.home) }.modifier(place(183, 27, 140, 108))
                RoundKey(symbol: "ellipsis", name: "More") { pages = [.extra] }.modifier(place(14, 498, 140, 108))
                RoundKey(symbol: "speaker.slash.fill", name: model.status?.muted == true ? "Muted" : "Mute",
                         isOn: model.status?.muted == true) { model.press(.mute) }
                    .modifier(place(351, 498, 140, 108))
                if showsNumbers {
                    NumberPad().modifier(place(115, 262, 276, 292))
                } else if model.settings.touchpad {
                    Touchpad().modifier(place(133, 268, 240, 280))
                } else {
                    Ring().modifier(place(107, 262, 292, 292))
                }
            }
        }
    }

    private struct Place: ViewModifier {
        let size: CGSize, center: CGPoint
        func body(content: Content) -> some View {
            content.frame(width: max(0, size.width), height: max(0, size.height)).position(center)
        }
    }
}

private struct RoundKey: View {
    let symbol: String
    let name: String
    var isOn = false
    let action: () -> Void

    var body: some View {
        GeometryReader { room in
            let side = room.size.height * 0.72
            TouchKey(name: name, area: Rectangle(), action: action) { isDown in
                VStack(spacing: 0) {
                    Circle().fill(isDown || isOn ? Color.keyDown : .keyFill).frame(width: side, height: side)
                        .overlay(Image(systemName: symbol).font(.system(size: side * 0.34)).foregroundColor(.ink))
                    Text(name).font(.system(size: max(10, side * 0.21))).foregroundColor(.quiet).frame(maxHeight: .infinity)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
    }
}

/// A tall key with two ends, such as volume up and down.
private struct TallKey: View {
    typealias End = (symbol: String, name: String, key: Key)
    @EnvironmentObject private var model: AppModel
    let name: String
    var value: String?
    let top: End, bottom: End

    var body: some View {
        GeometryReader { room in
            let width = room.size.width
            VStack(spacing: 0) {
                half(top, width)
                half(bottom, width)
            }
            .background(Color.keyFill)
            .overlay {
                VStack(spacing: 1) {
                    Text(name).foregroundColor(.quiet)
                    if let value { Text(value).foregroundColor(.ink) }
                }
                .font(.system(size: max(10, width * 0.165)))
                .allowsHitTesting(false)
                .accessibilityHidden(true)
            }
            .clipShape(Capsule())
        }
    }

    private func half(_ end: End, _ width: CGFloat) -> some View {
        TouchKey(name: end.name, repeats: true, area: Rectangle(), action: { model.press(end.key) }) { isDown in
            (isDown ? Color.keyDown : .keyFill)
                .overlay(alignment: end.key == top.key ? .top : .bottom) {
                    Image(systemName: end.symbol).font(.system(size: width * 0.32, weight: .medium)).foregroundColor(.ink)
                        .frame(height: width * 0.95)
                }
        }
    }
}

/// The big round key: four directions around OK.
private struct Ring: View {
    @EnvironmentObject private var model: AppModel
    private static let inner: CGFloat = 60 / 146

    private struct Part: Identifiable {
        let id: String, key: Key, angle: Double, x: CGFloat, y: CGFloat
    }

    private static let parts = [
        Part(id: "Up", key: .up, angle: -90, x: 0, y: -1), Part(id: "Right", key: .right, angle: 0, x: 1, y: 0),
        Part(id: "Down", key: .down, angle: 90, x: 0, y: 1), Part(id: "Left", key: .left, angle: 180, x: -1, y: 0),
    ]

    private struct Quarter: Shape {
        let middle: Angle
        func path(in rect: CGRect) -> Path {
            let center = CGPoint(x: rect.midX, y: rect.midY), radius = min(rect.width, rect.height) / 2
            var path = Path()
            path.addArc(center: center, radius: radius, startAngle: middle - .degrees(45), endAngle: middle + .degrees(45), clockwise: false)
            path.addArc(center: center, radius: radius * Ring.inner, startAngle: middle + .degrees(45),
                        endAngle: middle - .degrees(45), clockwise: true)
            path.closeSubpath()
            return path
        }
    }

    var body: some View {
        GeometryReader { room in
            let side = min(room.size.width, room.size.height), reach = side / 2 * 0.7
            ZStack {
                ForEach(Ring.parts) { part in
                    let quarter = Quarter(middle: .degrees(part.angle))
                    TouchKey(name: part.id, repeats: true, area: quarter, action: { model.press(part.key) }) { isDown in
                        quarter.fill(isDown ? Color.keyDown : .ground)
                            .overlay(Image(systemName: "arrowtriangle.\(part.id.lowercased()).fill")
                                .font(.system(size: side * 0.075)).foregroundColor(.ink)
                                .offset(x: part.x * reach, y: part.y * reach))
                    }
                }
                TouchKey(name: "OK", area: Circle(), action: { model.press(.ok) }) { isDown in
                    Circle().fill(isDown ? Color.keyDown : .ground)
                        .overlay(Circle().strokeBorder(Color.keyDown, lineWidth: 1))
                        .overlay(Text("OK").font(.system(size: max(14, side * 0.085))).foregroundColor(.ink))
                }
                .frame(width: side * Self.inner, height: side * Self.inner)
                Circle().strokeBorder(Color.keyDown, lineWidth: 1).allowsHitTesting(false).accessibilityHidden(true)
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
        RoundedRectangle(cornerRadius: 24).fill(Color.keyFill)
            .overlay(RoundedRectangle(cornerRadius: 24).strokeBorder(Color.keyDown, lineWidth: 1))
            .overlay(Text("Swipe to move\nTap for OK\nHold for Back").font(.footnote).multilineTextAlignment(.center).foregroundColor(.quiet))
            .contentShape(RoundedRectangle(cornerRadius: 24))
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
            let side = min(room.size.width / 3.5, room.size.height / 4.3), down = (room.size.height - side) / 3
            ForEach(0..<10, id: \.self) { digit in
                let row = digit == 0 ? 3 : (digit - 1) / 3, column = digit == 0 ? 1 : (digit - 1) % 3
                TouchKey(name: "\(digit)", area: Circle(), action: { model.press(.digit(digit)) }) { isDown in
                    Circle().fill(isDown ? Color.keyDown : .keyFill)
                        .overlay(Text("\(digit)").font(.system(size: side * 0.4)).foregroundColor(.ink))
                }
                .frame(width: side, height: side)
                .position(x: room.size.width / 2 + CGFloat(column - 1) * side * 1.25, y: CGFloat(row) * down + side / 2)
            }
        }
    }
}
