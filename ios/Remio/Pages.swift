import RemioKit
import SwiftUI

extension View {
    /// A list in the app's own colors.
    func remioList() -> some View { scrollContentBackground(.hidden).background(Color.ground) }
}

// MARK: - Type & send

struct SendView: View {
    @EnvironmentObject private var model: AppModel
    @State private var text = ""
    @State private var words = ""
    @State private var link = ""

    var body: some View {
        List {
            Group {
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
            .listRowBackground(Color.card)
        }
        .buttonStyle(PillButtonStyle())
        .scrollDismissesKeyboard(.interactively)
        .remioList()
        .pageStyle("Type & send")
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
                Group {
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
                .listRowBackground(Color.card)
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
