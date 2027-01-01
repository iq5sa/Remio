import RemioKit
import SwiftUI

struct ScenesView: View {
    @EnvironmentObject private var model: AppModel
    @State private var editing: TvScene?
    private let columns = [GridItem(.flexible(), spacing: 12), GridItem(.flexible())]

    var body: some View {
        ScrollView {
            LazyVGrid(columns: columns, spacing: 12) {
                ForEach(Array(model.settings.scenes.enumerated()), id: \.element.id) { item in
                    card(item.element, Color.blocks[item.offset % Color.blocks.count])
                }
                Button { editing = TvScene() } label: {
                    VStack(spacing: 8) {
                        Image(systemName: "plus").font(.title2)
                        Text("Add scene").font(.subheadline.weight(.medium))
                    }
                    .foregroundColor(.brand)
                    .frame(maxWidth: .infinity, minHeight: 136)
                    .overlay(RoundedRectangle(cornerRadius: 24, style: .continuous)
                        .strokeBorder(Color.brand.opacity(0.5), style: StrokeStyle(lineWidth: 1.5, dash: [6, 5])))
                    .contentShape(Rectangle())
                }
                .buttonStyle(TileButtonStyle())
            }
            .padding(16)
            Text("A scene does several things in one press.").font(.footnote).foregroundColor(.quiet).padding(.bottom, 16)
        }
        .pageStyle("Scenes")
        .sheet(item: $editing) { SceneEditor(scene: $0).preferredColorScheme(model.settings.look.scheme) }
    }

    private func card(_ scene: TvScene, _ color: Color) -> some View {
        Button { model.act("\(scene.name) is on", busy: "Starting \(scene.name)…") { try await $0.run(scene) } } label: {
            VStack(alignment: .leading, spacing: 4) {
                Image(systemName: symbol(scene)).font(.system(size: 17, weight: .semibold)).foregroundColor(.onStrong)
                    .frame(width: 40, height: 40).background(Circle().fill(Color.strong))
                Spacer(minLength: 6)
                Text(scene.name).font(.headline).foregroundColor(.ink).lineLimit(1)
                Text(summary(scene)).font(.caption).foregroundColor(.ink).opacity(0.8).lineLimit(2).multilineTextAlignment(.leading)
            }
            .frame(maxWidth: .infinity, minHeight: 104, alignment: .topLeading)
            .cardStyle(color)
        }
        .buttonStyle(TileButtonStyle())
        .accessibilityLabel("Run \(scene.name). \(summary(scene))")
        .overlay(alignment: .topTrailing) {
            Menu {
                Button { editing = scene } label: { Label("Edit", systemImage: "pencil") }
                Button(role: .destructive) { model.settings.scenes.removeAll { $0.id == scene.id } } label: { Label("Delete", systemImage: "trash") }
            } label: {
                Image(systemName: "ellipsis").foregroundColor(.ink).frame(width: 48, height: 48).contentShape(Rectangle())
            }
            .accessibilityLabel("Edit or delete \(scene.name)")
        }
    }

    private func symbol(_ scene: TvScene) -> String {
        if scene.off == true { return "power" }
        if scene.sleep != nil { return "moon.fill" }
        return scene.app == nil && scene.link == nil ? "wand.and.stars" : "play.fill"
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
        let text = steps.isEmpty ? "Does nothing yet" : steps.joined(separator: ", ")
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
            .remioList()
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
