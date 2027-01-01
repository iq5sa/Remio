import RemioKit
import SwiftUI

extension AppModel {
    /// What to say about the TV in two lines.
    func nowPlaying(at date: Date) -> (title: String, detail: String) {
        guard let status else {
            switch link {
            case .waitingForApproval: return ("Look at the TV", "Choose Allow there")
            case .connecting: return ("Connecting…", "Looking for the TV")
            case .online: return ("Reading the TV…", "")
            case .offline: return ("No TV connected", "Tap the name at the top to choose one")
            }
        }
        if !status.awake { return ("The TV is asleep", "Press Power to wake it") }
        guard let media = status.media else {
            let app = status.app.isEmpty ? status.window : settings.appName(status.app)
            return (app.isEmpty ? "The TV is on" : app, "Nothing playing")
        }
        let name = settings.appName(media.package), now = clock(position(at: date))
        let time = length > 0 ? "\(now) of \(clock(length))" : now
        let state = media.isPlaying ? time : media.state == "PAUSED" ? "Paused at \(now)" : "Loading"
        return media.title.isEmpty ? (name, state) : (media.title, state)
    }

    var isPlaying: Bool { status?.media?.isPlaying == true }
    var canSeek: Bool { status?.media != nil && length > 0 }
}

/// What is on. Tap it for the whole player.
struct PlayerCard: View {
    @EnvironmentObject private var model: AppModel
    let open: () -> Void

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { now in
            let text = model.nowPlaying(at: now.date)
            HStack(spacing: 4) {
                Button(action: open) {
                    HStack(spacing: 12) {
                        badge
                        VStack(alignment: .leading, spacing: 2) {
                            Text(text.title).font(.subheadline.weight(.bold)).foregroundColor(.white)
                            if !text.detail.isEmpty {
                                Text(text.detail).font(.caption.monospacedDigit()).foregroundColor(.white.opacity(0.75))
                            }
                        }
                        .lineLimit(1)
                        Spacer(minLength: 0)
                    }
                    .frame(maxHeight: .infinity)
                    .contentShape(Rectangle())
                }
                .disabled(model.status?.media == nil)
                .accessibilityHint("Opens the player")
                if model.status?.media != nil {
                    if model.canSeek {
                        button("gobackward.30", "Back 30 seconds", .white, .clear) { model.jump(-30) }
                    }
                    button(model.isPlaying ? "pause.fill" : "play.fill", model.isPlaying ? "Pause" : "Play", .onSun, .white) {
                        model.act { try await $0.media(.playPause) }
                    }
                }
            }
            .padding(.horizontal, 12)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Color.slab)
            .overlay(alignment: .bottomLeading) {
                if model.canSeek {
                    GeometryReader { room in
                        Capsule().fill(Color.white.opacity(0.15))
                        Capsule().fill(Color.sun).frame(width: room.size.width * CGFloat(model.position(at: now.date)) / CGFloat(max(1, model.length)))
                    }
                    .frame(height: 4)
                    .padding(.horizontal, 26)
                    .padding(.bottom, 3)
                    .accessibilityHidden(true)
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: 24, style: .continuous))
        }
    }

    @ViewBuilder private var badge: some View {
        let package = model.status?.media?.package ?? model.status?.app ?? ""
        if package.isEmpty || model.status?.awake == false {
            Image(systemName: model.status?.awake == false ? "moon.fill" : "tv").foregroundColor(.white)
                .frame(width: 46, height: 46)
                .background(Block(color: .white.opacity(0.15), radius: 15))
        } else {
            AppBadge(package: package, name: model.settings.appName(package), size: 46)
        }
    }

    private func button(_ symbol: String, _ name: String, _ ink: Color, _ fill: Color, action: @escaping () -> Void) -> some View {
        Button {
            Haptic.tap()
            action()
        } label: {
            Image(systemName: symbol).font(.system(size: 19, weight: .semibold)).foregroundColor(ink)
                .frame(width: 46, height: 46).background(Circle().fill(fill)).contentShape(Circle())
        }
        .accessibilityLabel(name)
    }
}

/// The whole player: seek, skip, and go to an exact time.
struct PlayerSheet: View {
    @EnvironmentObject private var model: AppModel
    @State private var dragged: Double?
    @State private var asksTime = false
    @State private var time = ""

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { now in
            let text = model.nowPlaying(at: now.date), position = model.position(at: now.date)
            VStack(spacing: 20) {
                HStack(spacing: 14) {
                    if let package = model.status?.media?.package {
                        AppBadge(package: package, name: model.settings.appName(package), size: 60)
                    }
                    VStack(alignment: .leading, spacing: 3) {
                        Text(text.title).font(.title3.weight(.bold)).foregroundColor(.ink).lineLimit(2)
                        let detail = detail
                        if !detail.isEmpty { Text(detail).font(.subheadline).foregroundColor(.quiet).lineLimit(1) }
                    }
                    Spacer(minLength: 0)
                }
                if model.canSeek {
                    seekBar(position)
                } else {
                    Text("This video or app doesn't say how long it is, so you can't choose a time.")
                        .font(.footnote).foregroundColor(.quiet).multilineTextAlignment(.center)
                }
                buttons
                if model.canSeek {
                    Button {
                        time = clock(position)
                        asksTime = true
                    } label: { Label("Go to a time", systemImage: "clock") }
                        .buttonStyle(PillButtonStyle())
                }
            }
            .padding(24)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .background(Color.ground.ignoresSafeArea())
        .presentationDetents([.height(370)])
        .presentationDragIndicator(.visible)
        .alert("Go to a time", isPresented: $asksTime) {
            TextField("12:30", text: $time).keyboardType(.numbersAndPunctuation)
            Button("Go") { model.seek(text: time) }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("For example 12:30, 1:05:00, +30, -30 or 50%")
        }
    }

    private var detail: String {
        guard let media = model.status?.media else { return "" }
        let name = model.settings.appName(media.package)
        return [media.subtitle, media.title.isEmpty ? "" : name].filter { !$0.isEmpty }.joined(separator: " · ")
    }

    private func seekBar(_ position: Int) -> some View {
        VStack(spacing: 2) {
            Slider(value: Binding(get: { dragged ?? Double(position) }, set: { dragged = $0 }), in: 0...Double(model.length)) { editing in
                if !editing, let target = dragged {
                    model.seek(to: Int(target))
                    dragged = nil
                }
            }
            .accessibilityLabel("Position in the video")
            .accessibilityValue(clock(position))
            HStack {
                Text(clock(Int(dragged ?? Double(position))))
                Spacer()
                Text(clock(model.length))
            }
            .font(.caption.monospacedDigit()).foregroundColor(.quiet)
        }
    }

    private var buttons: some View {
        HStack(spacing: 0) {
            button("backward.end.fill", "Previous") { model.act { try await $0.media(.previous) } }
            if model.canSeek {
                button("gobackward.30", "Back 30 seconds") { model.jump(-30) }
            } else {
                button("backward.fill", "Back a few seconds") { model.act { try await $0.media(.rewind) } }
            }
            Button {
                Haptic.tap()
                model.act { try await $0.media(.playPause) }
            } label: {
                Image(systemName: model.isPlaying ? "pause.fill" : "play.fill").font(.system(size: 26)).foregroundColor(.onSun)
                    .frame(width: 68, height: 68).background(Circle().fill(Color.sun))
            }
            .buttonStyle(TileButtonStyle())
            .accessibilityLabel(model.isPlaying ? "Pause" : "Play")
            if model.canSeek {
                button("goforward.30", "Forward 30 seconds") { model.jump(30) }
            } else {
                button("forward.fill", "Forward a few seconds") { model.act { try await $0.media(.forward) } }
            }
            button("forward.end.fill", "Next") { model.act { try await $0.media(.next) } }
        }
    }

    private func button(_ symbol: String, _ name: String, action: @escaping () -> Void) -> some View {
        Button {
            Haptic.tap()
            action()
        } label: {
            Image(systemName: symbol).font(.system(size: 22)).foregroundColor(.ink).frame(maxWidth: .infinity, minHeight: 56).contentShape(Rectangle())
        }
        .accessibilityLabel(name)
    }
}
