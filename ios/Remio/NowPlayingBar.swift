import RemioKit
import SwiftUI

/// What the TV is doing, with the player's buttons. It stays below every page.
struct NowPlayingBar: View {
    @EnvironmentObject private var model: AppModel
    @State private var dragged: Double?
    @State private var asksTime = false
    @State private var time = ""

    private var media: TvStatus.Media? { model.status?.media }

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { now in
            VStack(spacing: 4) {
                HStack {
                    button("backward.end.fill", "Previous") { model.act { try await $0.media(.previous) } }
                    Spacer()
                    button("backward.fill", "Back a few seconds") { model.act { try await $0.media(.rewind) } }
                    Spacer()
                    Button { model.act { try await $0.media(.playPause) } } label: {
                        Image(systemName: media?.isPlaying == true ? "pause.fill" : "play.fill")
                            .font(.system(size: 19)).foregroundColor(.onInk)
                            .frame(width: 44, height: 44).background(Circle().fill(Color.ink))
                    }
                    .accessibilityLabel(media?.isPlaying == true ? "Pause" : "Play")
                    Spacer()
                    button("forward.fill", "Forward a few seconds") { model.act { try await $0.media(.forward) } }
                    Spacer()
                    button("forward.end.fill", "Next") { model.act { try await $0.media(.next) } }
                }
                if media != nil, model.length > 0 { seekRow(model.position(at: now.date)) }
                VStack(spacing: 1) {
                    Text(title).font(.subheadline.weight(.semibold)).foregroundColor(.ink)
                    let detail = detail(model.position(at: now.date))
                    if !detail.isEmpty { Text(detail).font(.caption).foregroundColor(.quiet) }
                }
                .lineLimit(1)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
        }
        .background(Color.card)
        .overlay(alignment: .top) { Color.hairline.frame(height: 1) }
        .alert("Go to a time", isPresented: $asksTime) {
            TextField("12:30", text: $time).keyboardType(.numbersAndPunctuation)
            Button("Go") { model.seek(text: time) }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("For example 12:30, 1:05:00, +30, -30 or 50%")
        }
    }

    private func button(_ symbol: String, _ name: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol).font(.system(size: 19)).foregroundColor(.ink).frame(width: 44, height: 44)
        }
        .accessibilityLabel(name)
    }

    /// Small text that is still easy to hit.
    private func touchable(_ text: String) -> some View {
        Text(text).frame(minWidth: 40, minHeight: 44).contentShape(Rectangle())
    }

    private func seekRow(_ position: Int) -> some View {
        HStack(spacing: 2) {
            Button { model.jump(-30) } label: { touchable("−30") }.accessibilityLabel("Back 30 seconds")
            Button {
                time = clock(position)
                asksTime = true
            } label: { touchable(clock(Int(dragged ?? Double(position)))) }
            .accessibilityHint("Go to an exact time")
            Slider(value: Binding(get: { dragged ?? Double(position) }, set: { dragged = $0 }), in: 0...Double(model.length)) { editing in
                if !editing, let target = dragged {
                    model.seek(to: Int(target))
                    dragged = nil
                }
            }
            .accessibilityLabel("Position in the video")
            .accessibilityValue(clock(position))
            Text(clock(model.length)).foregroundColor(.quiet)
            Button { model.jump(30) } label: { touchable("+30") }.accessibilityLabel("Forward 30 seconds")
        }
        .padding(.vertical, -6)  // The touch areas may reach into the space around the row.
        .font(.caption.monospacedDigit())
        .foregroundColor(.ink)
    }

    private var title: String {
        guard let status = model.status else {
            return model.link == .waitingForApproval ? "Look at the TV" : model.isOnline ? "Reading the TV…" : "No TV connected"
        }
        if !status.awake { return "The TV is asleep" }
        if let media { return media.title.isEmpty ? model.settings.appName(media.package) : media.title }
        let app = status.app.isEmpty ? status.window : model.settings.appName(status.app)
        return app.isEmpty ? "TV is on" : app
    }

    private func detail(_ position: Int) -> String {
        guard let status = model.status else {
            return model.link == .waitingForApproval ? "Choose Allow, and tick Always allow from this computer" : ""
        }
        if !status.awake { return "Press Power to wake it" }
        guard let media else { return "Nothing playing" }
        let state = media.isPlaying ? "Playing" : media.state == "PAUSED" ? "Paused" : "Loading"
        return [media.subtitle, media.title.isEmpty ? "" : model.settings.appName(media.package), state,
                model.length > 0 ? "" : clock(position)].filter { !$0.isEmpty }.joined(separator: " · ")
    }
}
