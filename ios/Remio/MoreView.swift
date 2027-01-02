import RemioKit
import SwiftUI

/// Everything that isn't needed every day.
struct MoreView: View {
    @EnvironmentObject private var model: AppModel
    @Binding var choosingTv: Bool
    @Binding var mirroring: Bool
    @State private var rows: [(name: String, value: String)] = []
    @State private var picture: Picture?
    @State private var confirmsRestart = false
    @State private var asksMinutes = false
    @State private var minutes = ""

    private struct Picture: Identifiable {
        let id = UUID()
        let image: UIImage
    }

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                tvCard
                mirrorCard
                LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 10), count: 3), spacing: 10) {
                    tile("mic.fill", "Assistant", .sky) { model.press(.assistant) }
                    tile("captions.bubble.fill", "Subtitles", .peach) { model.press(.subtitles) }
                    tile("gearshape.fill", "TV settings", .mint) { model.press(.settings) }
                    tile("camera.fill", "Screenshot", .lilac, action: takePicture)
                    tile("memorychip", "Free memory", .sky, action: freeMemory)
                    tile("arrow.triangle.2.circlepath", "Restart TV", .peach) { confirmsRestart = true }
                }
                volumeCard
                timerCard
                if !rows.isEmpty { detailsCard }
                VStack(alignment: .leading, spacing: 10) {
                    title("Look", "circle.lefthalf.filled")
                    Picker("Look", selection: $model.settings.look) {
                        ForEach(Look.allCases, id: \.self) { Text($0.name) }
                    }
                    .pickerStyle(.segmented)
                }
                .cardStyle()
            }
            .padding(16)
        }
        .pageStyle("More")
        .refreshable { load() }
        .onAppear(perform: load)
        .onChange(of: model.link) { if $0 == .online { load() } else if $0 == .offline { rows = [] } }
        .confirmationDialog("Restart the TV now?", isPresented: $confirmsRestart, titleVisibility: .visible) {
            Button("Restart", role: .destructive) { model.act("The TV is restarting") { try await $0.restart() } }
        }
        .alert("Sleep timer", isPresented: $asksMinutes) {
            TextField("Minutes", text: $minutes).keyboardType(.numberPad)
            Button("Start") { start(Int(minutes) ?? 0) }
            Button("Cancel", role: .cancel) {}
        }
        .sheet(item: $picture) { picture in
            let image = Image(uiImage: picture.image)
            NavigationStack {
                image.resizable().scaledToFit().padding()
                    .toolbar { ShareLink(item: image, preview: SharePreview("TV screenshot", image: image)) }
                    .navigationTitle("TV screenshot")
                    .navigationBarTitleDisplayMode(.inline)
            }
        }
    }

    // MARK: Cards

    private func title(_ text: String, _ symbol: String) -> some View {
        Label(text, systemImage: symbol).font(.subheadline.weight(.semibold)).foregroundColor(.ink)
    }

    private var tvCard: some View {
        Button { choosingTv = true } label: {
            HStack(spacing: 14) {
                Image(systemName: "tv").font(.system(size: 20, weight: .medium)).foregroundColor(.onStrong)
                    .frame(width: 48, height: 48)
                    .background(RoundedRectangle(cornerRadius: 14, style: .continuous).fill(Color.strong))
                VStack(alignment: .leading, spacing: 2) {
                    Text(model.heading).font(.headline).foregroundColor(.ink).lineLimit(1)
                    Text(model.isOnline ? "Connected" : "Tap to choose a TV").font(.subheadline)
                        .foregroundColor(model.isOnline ? .online : .quiet)
                }
                Spacer()
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundColor(.quiet)
            }
            .cardStyle()
        }
        .buttonStyle(TileButtonStyle())
        .accessibilityHint("Choose a TV")
    }

    private var mirrorCard: some View {
        Button { mirroring = true } label: {
            HStack(spacing: 14) {
                Image(systemName: "rectangle.on.rectangle").font(.system(size: 20, weight: .semibold)).foregroundColor(.ink)
                    .frame(width: 48, height: 48)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Mirror with AirPlay").font(.headline).foregroundColor(.ink)
                    Text("Less delay, but more steps").font(.subheadline).foregroundColor(.ink)
                }
                Spacer()
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundColor(.ink)
            }
            .cardStyle(.mint)
        }
        .buttonStyle(TileButtonStyle())
    }

    private func tile(_ symbol: String, _ name: String, _ color: Color, action: @escaping () -> Void) -> some View {
        Button {
            Haptic.tap()
            action()
        } label: {
            VStack(spacing: 8) {
                Image(systemName: symbol).font(.system(size: 20, weight: .semibold)).foregroundColor(.ink).frame(height: 24)
                Text(name).font(.caption).foregroundColor(.ink).lineLimit(1).minimumScaleFactor(0.8)
            }
            .frame(maxWidth: .infinity, minHeight: 80)
            .background(Block(color: color, radius: 22))
        }
        .buttonStyle(TileButtonStyle())
    }

    private var volumeCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                title("Volume", "speaker.wave.2.fill")
                Spacer()
                Text("\(Int(model.volume))").font(.subheadline.monospacedDigit()).foregroundColor(.quiet)
            }
            Slider(value: Binding(get: { model.volume }, set: { level in
                guard level != model.volume else { return }
                model.volume = level
                model.volumeMoved()
            }), in: 0...Double(max(1, model.status?.volumeMax ?? 100)), step: 1)
                .accessibilityLabel("Volume")
        }
        .disabled(model.status?.volume == nil)
        .cardStyle()
    }

    private var timerCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            TimelineView(.periodic(from: .now, by: 1)) { now in
                let left = model.timerLeft(at: now.date)
                HStack {
                    title("Sleep timer", "moon.fill")
                    Spacer()
                    Text(left.map { clock($0) } ?? "Off").font(.subheadline.monospacedDigit()).foregroundColor(left == nil ? .quiet : .brand)
                    if left != nil {
                        Button("Cancel") { model.act("Sleep timer is off") { try await $0.cancelTimer() } }
                            .font(.subheadline.weight(.medium)).foregroundColor(.powerRed).padding(.leading, 6)
                    }
                }
            }
            HStack(spacing: 8) {
                ForEach([15, 30, 60, 90], id: \.self) { value in
                    Button { start(value) } label: { Text("\(value)").frame(maxWidth: .infinity) }.accessibilityLabel("\(value) minutes")
                }
                Button { asksMinutes = true } label: { Image(systemName: "ellipsis").frame(maxWidth: .infinity) }
                    .accessibilityLabel("Another number of minutes")
            }
            .buttonStyle(PillButtonStyle())
            Text("Minutes until the TV turns off. You can close this app.").font(.caption).foregroundColor(.quiet)
        }
        .cardStyle()
    }

    private var detailsCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            title("TV details", "info.circle.fill")
            ForEach(rows, id: \.name) { row in
                HStack(alignment: .top) {
                    Text(row.name).foregroundColor(.quiet)
                    Spacer()
                    Text(row.value).foregroundColor(.ink).multilineTextAlignment(.trailing).textSelection(.enabled)
                }
                .font(.subheadline)
            }
        }
        .cardStyle()
    }

    // MARK: Actions

    private func start(_ minutes: Int) {
        guard (1...1440).contains(minutes) else { return model.say("Enter between 1 and 1440 minutes.", isError: true) }
        model.act("The TV turns off in \(minutes) min") { try await $0.sleep(in: minutes) }
    }

    private func load() {
        guard model.isOnline else { return }
        model.act { rows = try await $0.info() }
    }

    private func takePicture() {
        model.act(busy: "Taking a picture…") { tv in
            guard let image = UIImage(data: try await tv.screenshot()) else { throw TvError("The TV did not return a picture.") }
            picture = Picture(image: image)
        }
    }

    private func freeMemory() {
        model.act(busy: "Closing idle apps…") { tv in
            let memory = try await tv.freeMemory()
            model.say("Free memory: \(memory.before) MB before, \(memory.after) MB now")
            load()
        }
    }
}
