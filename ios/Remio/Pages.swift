import RemioKit
import SwiftUI

extension View {
    /// A list in the app's own colors.
    func remioList() -> some View { scrollContentBackground(.hidden).background(Color.ground) }
}

// MARK: - Extra buttons

struct ExtraView: View {
    @EnvironmentObject private var model: AppModel
    @Binding var pages: [Page]
    @State private var asksMinutes = false
    @State private var minutes = ""

    var body: some View {
        VStack(spacing: 0) {
            CellGrid {
                Cell(symbol: "keyboard", name: "Type…") { pages = [.send] }
                Cell(symbol: "mic", name: "Assistant") { model.press(.assistant) }
                Cell(symbol: "captions.bubble", name: "Subtitles") { model.press(.subtitles) }
                Cell(symbol: "hand.draw", name: "Touchpad", isOn: model.settings.touchpad) {
                    model.settings.touchpad.toggle()
                    pages = []
                }
                Cell(symbol: "info.circle", name: "TV details") { pages = [.device] }
                Cell(symbol: "gearshape", name: "TV settings") { model.press(.settings) }
            }
            List {
                Section("Volume") {
                    HStack {
                        Slider(value: Binding(get: { model.volume }, set: { level in
                            guard level != model.volume else { return }
                            model.volume = level
                            model.volumeMoved()
                        }), in: 0...Double(max(1, model.status?.volumeMax ?? 100)), step: 1)
                            .accessibilityLabel("Volume")
                        Text("\(Int(model.volume))").monospacedDigit().frame(minWidth: 28, alignment: .trailing)
                    }
                    .disabled(model.status?.volume == nil)
                }
                Section {
                    TimelineView(.periodic(from: .now, by: 1)) { now in
                        let left = model.timerLeft(at: now.date)
                        HStack {
                            Text(left.map { "TV turns off in \(clock($0))" } ?? "Off").monospacedDigit()
                            Spacer()
                            if left != nil {
                                Button("Cancel") { model.act("Sleep timer is off") { try await $0.cancelTimer() } }
                            }
                        }
                    }
                    HStack {
                        ForEach([15, 30, 60, 90], id: \.self) { value in
                            Button("\(value)") { start(value) }.accessibilityLabel("\(value) minutes")
                        }
                        Button("Other") { asksMinutes = true }
                    }
                } header: {
                    Text("Sleep timer")
                } footer: {
                    Text("Minutes until the TV turns off. The timer runs on the TV, so you can close this app.").foregroundColor(.quiet)
                }
            }
            .buttonStyle(PillButtonStyle())
            .remioList()
        }
        .alert("Sleep timer", isPresented: $asksMinutes) {
            TextField("Minutes", text: $minutes).keyboardType(.numberPad)
            Button("Start") { start(Int(minutes) ?? 0) }
            Button("Cancel", role: .cancel) {}
        }
    }

    private func start(_ minutes: Int) {
        guard (1...1440).contains(minutes) else { return model.say("Enter between 1 and 1440 minutes.", isError: true) }
        model.act("The TV turns off in \(minutes) min") { try await $0.sleep(in: minutes) }
    }
}

// MARK: - Apps

struct AppsView: View {
    @EnvironmentObject private var model: AppModel
    @State private var search = ""
    @State private var renaming: String?
    @State private var newName = ""

    private func matching(_ apps: [String: String]) -> [String] {
        let query = search.trimmingCharacters(in: .whitespaces).lowercased()
        return apps.keys
            .filter { query.isEmpty || $0.lowercased().contains(query) || model.settings.appName($0).lowercased().contains(query) }
            .sorted { model.settings.appName($0).localizedCaseInsensitiveCompare(model.settings.appName($1)) == .orderedAscending }
    }

    var body: some View {
        let shown = matching(model.apps), favorites = Set(model.favorites), hidden = matching(model.hiddenApps)
        List {
            section("Favorites", shown.filter(favorites.contains), isFavorite: true)
            section("Apps", shown.filter { !favorites.contains($0) })
            section("Hidden on the TV", hidden, isHidden: true)
        }
        .remioList()
        .searchable(text: $search, prompt: "Search apps")
        .autocorrectionDisabled()
        .refreshable { model.loadApps() }
        .overlay {
            if model.apps.isEmpty {
                Text(model.isOnline ? "Reading the TV's apps…" : "Connect to a TV to see its apps.").foregroundColor(.quiet)
            }
        }
        .alert("Rename app", isPresented: Binding(get: { renaming != nil }, set: { if !$0 { renaming = nil } }), presenting: renaming) { package in
            TextField("Name", text: $newName)
            Button("Save") { model.renameApp(package, to: newName) }
            Button("Cancel", role: .cancel) {}
        } message: { _ in
            Text("The name is only used in this app.")
        }
    }

    @ViewBuilder
    private func section(_ title: String, _ packages: [String], isFavorite: Bool = false, isHidden: Bool = false) -> some View {
        if !packages.isEmpty {
            Section(title) {
                ForEach(packages, id: \.self) { package in
                    HStack {
                        Button {
                            if isHidden { model.setHidden(package, false) } else { model.launch(package) }
                        } label: {
                            Text(model.settings.appName(package)).foregroundColor(isHidden ? .quiet : .ink)
                                .frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
                        }
                        .accessibilityHint(isHidden ? "Show this app on the TV again" : "Open on the TV")
                        Menu { actions(package, isFavorite: isFavorite, isHidden: isHidden) } label: {
                            Image(systemName: "ellipsis").foregroundColor(.quiet).frame(width: 40, height: 32).contentShape(Rectangle())
                        }
                        .accessibilityLabel("More for \(model.settings.appName(package))")
                    }
                    .buttonStyle(.borderless)
                }
            }
        }
    }

    @ViewBuilder
    private func actions(_ package: String, isFavorite: Bool, isHidden: Bool) -> some View {
        if isHidden {
            Button { model.setHidden(package, false) } label: { Label("Show on the TV", systemImage: "eye") }
        } else {
            Button { model.close(package) } label: { Label("Close", systemImage: "xmark") }
            Button { model.toggleFavorite(package) } label: {
                Label(isFavorite ? "Remove from favorites" : "Add to favorites", systemImage: isFavorite ? "star.slash" : "star")
            }
            Button { model.setHidden(package, true) } label: { Label("Hide on the TV", systemImage: "eye.slash") }
        }
        Button {
            newName = model.settings.appName(package)
            renaming = package
        } label: { Label("Rename", systemImage: "pencil") }
    }
}

// MARK: - Type & send

struct SendView: View {
    @EnvironmentObject private var model: AppModel
    @State private var text = ""
    @State private var words = ""
    @State private var link = ""

    var body: some View {
        List {
            Section {
                HStack {
                    TextField("Text for the box selected on the TV", text: $text)
                        .autocorrectionDisabled().textInputAutocapitalization(.never)
                        .onSubmit { type(enter: true) }
                    Button { model.press(.delete) } label: { Image(systemName: "delete.left") }
                        .buttonStyle(.borderless).accessibilityLabel("Delete one character on the TV")
                }
                HStack {
                    Spacer()
                    Button("Type") { type(enter: false) }
                    Button("Type + Enter") { type(enter: true) }.buttonStyle(PillButtonStyle(strong: true))
                }
                .disabled(text.isEmpty)
            } header: {
                Text("Type on the TV")
            } footer: {
                Text("English letters, numbers and symbols only. For Arabic, use the YouTube search.").foregroundColor(.quiet)
            }
            Section("Search YouTube") {
                HStack {
                    TextField("Any language", text: $words).submitLabel(.search).onSubmit(searchYouTube)
                    Button("Search", action: searchYouTube).buttonStyle(PillButtonStyle(strong: true)).disabled(words.isEmpty)
                }
            }
            Section {
                HStack {
                    TextField("https://…", text: $link)
                        .keyboardType(.URL).autocorrectionDisabled().textInputAutocapitalization(.never)
                    PasteButton(payloadType: String.self) { pasted in
                        Task { @MainActor in link = pasted.first?.trimmingCharacters(in: .whitespacesAndNewlines) ?? link }
                    }
                    .labelStyle(.iconOnly)
                }
                Picker("Play with", selection: $model.settings.player) {
                    ForEach(Player.allCases, id: \.self) { Text($0.name) }
                }
                HStack {
                    Spacer()
                    Button("Open") {
                        let link = link
                        model.act("Opened on the TV") { try await $0.open(link: link) }
                    }
                    Button("Play") {
                        let link = link, player = model.settings.player
                        model.act("Playing in \(player.name)", busy: "Opening \(player.name)…") { try await $0.play(link: link, with: player) }
                    }
                    .buttonStyle(PillButtonStyle(strong: true))
                }
                .disabled(link.isEmpty)
            } header: {
                Text("Open a link")
            } footer: {
                Text("Open uses the TV's default app. Play uses the chosen player.").foregroundColor(.quiet)
            }
        }
        .buttonStyle(PillButtonStyle())
        .scrollDismissesKeyboard(.interactively)
        .remioList()
    }

    private func type(enter: Bool) {
        let text = text
        if !text.isEmpty { model.act("Typed on the TV") { try await $0.type(text, enter: enter) } }
    }

    private func searchYouTube() {
        let words = words
        model.act("Searching YouTube for \(words)") { try await $0.searchYouTube(words) }
    }
}

// MARK: - Scenes

struct ScenesView: View {
    @EnvironmentObject private var model: AppModel
    @State private var editing: TvScene?

    var body: some View {
        List {
            Section {
                ForEach(model.settings.scenes) { scene in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(scene.name).font(.headline)
                            Text(summary(scene)).font(.caption).foregroundColor(.quiet)
                        }
                        Spacer()
                        Button { editing = scene } label: { Image(systemName: "pencil").frame(width: 40, height: 40) }
                            .accessibilityLabel("Edit \(scene.name)")
                        Button { model.act("\(scene.name) is on", busy: "Starting \(scene.name)…") { try await $0.run(scene) } } label: {
                            Image(systemName: "play.fill").foregroundColor(.onInk).frame(width: 40, height: 40)
                                .background(Circle().fill(Color.ink))
                        }
                        .accessibilityLabel("Run \(scene.name)")
                    }
                    .buttonStyle(.borderless)
                }
                .onDelete { model.settings.scenes.remove(atOffsets: $0) }
                .onMove { model.settings.scenes.move(fromOffsets: $0, toOffset: $1) }
            } footer: {
                Text("A scene does several things in one press. Swipe left to delete one.").foregroundColor(.quiet)
            }
            Button { editing = TvScene() } label: { Label("Add scene", systemImage: "plus") }
        }
        .remioList()
        .toolbar { EditButton() }
        .sheet(item: $editing) { SceneEditor(scene: $0).preferredColorScheme(model.settings.look.scheme) }
    }

    private func summary(_ scene: TvScene) -> String {
        if scene.off == true { return "Pause and turn the TV off" }
        var steps = scene.wake == true ? ["turn on"] : []
        if let volume = scene.volume { steps.append("volume \(volume)") }
        if let link = scene.link, !link.isEmpty {
            steps.append("open a link")
        } else if let app = scene.app, !app.isEmpty {
            steps.append("open \(model.settings.appName(app))")
        }
        if let sleep = scene.sleep { steps.append("off after \(sleep) min") }
        let text = steps.isEmpty ? "Does nothing yet" : steps.joined(separator: ", then ")
        return text.prefix(1).uppercased() + text.dropFirst()
    }
}

private struct SceneEditor: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    @State var scene: TvScene

    private var packages: [String] {
        Set(model.apps.keys).union([scene.app].compactMap { $0 })
            .sorted { model.settings.appName($0).localizedCaseInsensitiveCompare(model.settings.appName($1)) == .orderedAscending }
    }

    var body: some View {
        NavigationStack {
            Form {
                TextField("Name, for example Movie night", text: $scene.name)
                Toggle("Pause and turn the TV off", isOn: flag(\.off))
                if scene.off != true {
                    Section {
                        Toggle("Turn the TV on first", isOn: flag(\.wake))
                        Picker("App", selection: $scene.app) {
                            Text("Don't change").tag(String?.none)
                            ForEach(packages, id: \.self) { Text(model.settings.appName($0)).tag(String?.some($0)) }
                        }
                        TextField("Link, opens instead of the app", text: Binding(
                            get: { scene.link ?? "" }, set: { scene.link = $0.isEmpty ? nil : $0 }))
                            .keyboardType(.URL).autocorrectionDisabled().textInputAutocapitalization(.never)
                    }
                    Section {
                        Toggle("Set the volume", isOn: Binding(get: { scene.volume != nil }, set: { scene.volume = $0 ? 15 : nil }))
                        if let volume = scene.volume {
                            Stepper("Volume \(volume)", value: Binding(get: { volume }, set: { scene.volume = $0 }), in: 0...100)
                        }
                        Stepper(scene.sleep.map { "Turn off after \($0) min" } ?? "No sleep timer",
                                value: Binding(get: { scene.sleep ?? 0 }, set: { scene.sleep = $0 == 0 ? nil : $0 }), in: 0...600, step: 15)
                    }
                }
            }
            .toggleStyle(SwitchToggleStyle(tint: .green))
            .navigationTitle("Scene")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save", action: save).disabled(scene.name.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
        }
    }

    private func flag(_ path: WritableKeyPath<TvScene, Bool?>) -> Binding<Bool> {
        Binding(get: { scene[keyPath: path] == true }, set: { scene[keyPath: path] = $0 ? true : nil })
    }

    private func save() {
        scene.name = scene.name.trimmingCharacters(in: .whitespaces)
        if let index = model.settings.scenes.firstIndex(where: { $0.id == scene.id }) {
            model.settings.scenes[index] = scene
        } else {
            model.settings.scenes.append(scene)
        }
        dismiss()
    }
}

// MARK: - TV details

struct DeviceView: View {
    @EnvironmentObject private var model: AppModel
    @State private var rows: [(name: String, value: String)] = []
    @State private var picture: Picture?
    @State private var confirmsRestart = false

    private struct Picture: Identifiable {
        let id = UUID()
        let image: UIImage
    }

    var body: some View {
        VStack(spacing: 0) {
            CellGrid {
                Cell(symbol: "camera", name: "Screenshot", action: takePicture)
                Cell(symbol: "memorychip", name: "Free memory", action: freeMemory)
                Cell(symbol: "arrow.triangle.2.circlepath", name: "Restart TV") { confirmsRestart = true }
            }
            List(rows, id: \.name) { row in
                HStack {
                    Text(row.name).foregroundColor(.quiet)
                    Spacer()
                    Text(row.value).multilineTextAlignment(.trailing).textSelection(.enabled)
                }
            }
            .remioList()
            .refreshable { load() }
        }
        .onAppear(perform: load)
        .confirmationDialog("Restart the TV now?", isPresented: $confirmsRestart, titleVisibility: .visible) {
            Button("Restart", role: .destructive) { model.act("The TV is restarting") { try await $0.restart() } }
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

    private func load() {
        guard model.isOnline else { return }
        model.act { tv in
            rows = try await tv.info()
        }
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

// MARK: - Choosing a TV

struct ConnectView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    @State private var address = ""
    @State private var renaming: SavedTv?
    @State private var newName = ""

    var body: some View {
        NavigationStack {
            List {
                if model.link == .waitingForApproval {
                    Label("Choose Allow on the TV, and tick Always allow from this computer.", systemImage: "tv")
                } else if case .connecting(let address) = model.link {
                    HStack(spacing: 10) { ProgressView(); Text("Connecting to \(address)…") }
                }
                if !model.settings.devices.isEmpty {
                    Section("Your TVs") { ForEach(model.settings.devices, content: saved) }
                }
                Section {
                    Button { model.findTvs() } label: {
                        HStack {
                            Label(model.isSearching ? "Looking on your Wi-Fi…" : "Find TVs", systemImage: "magnifyingglass")
                            if model.isSearching { Spacer(); ProgressView() }
                        }
                    }
                    .disabled(model.isSearching)
                    ForEach(model.foundTvs, id: \.self) { found in Button(found) { model.connect(to: found) } }
                }
                Section("IP address") {
                    HStack {
                        TextField("192.168.1.50", text: $address)
                            .keyboardType(.numbersAndPunctuation).autocorrectionDisabled().textInputAutocapitalization(.never)
                            .onSubmit { model.connect(to: address) }
                        Button("Connect") { model.connect(to: address) }.disabled(address.isEmpty)
                    }
                }
                Section("The first time") {
                    Text("1. On the TV, open Settings > System > About and press the build number 7 times.\n"
                         + "2. In Developer options, turn on USB debugging or network debugging.\n"
                         + "3. Connect here, then choose Allow on the TV.")
                        .font(.footnote).foregroundColor(.quiet)
                }
            }
            .remioList()
            .navigationTitle("Choose a TV")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Done") { dismiss() } }
            .overlay(alignment: .bottom) { NoteView().padding(.bottom, 24) }
        }
        .onChange(of: model.link) { if $0 == .online { dismiss() } }
        .alert("Rename TV", isPresented: Binding(get: { renaming != nil }, set: { if !$0 { renaming = nil } }), presenting: renaming) { device in
            TextField("Name", text: $newName)
            Button("Save") { model.rename(device, to: newName) }
            Button("Cancel", role: .cancel) {}
        }
    }

    private func saved(_ device: SavedTv) -> some View {
        Button { model.connect(to: device.address) } label: {
            HStack {
                VStack(alignment: .leading) {
                    Text(device.name)
                    Text(device.address).font(.caption).foregroundColor(.quiet)
                }
                Spacer()
                if model.isOnline, device.address == model.settings.lastDevice {
                    Image(systemName: "checkmark").accessibilityLabel("Connected")
                }
            }
            .contentShape(Rectangle())
        }
        .swipeActions {
            Button("Forget", role: .destructive) { model.forget(device) }
            Button("Rename") {
                newName = device.name
                renaming = device
            }
        }
    }
}
