import RemioKit
import SwiftUI

struct AppsView: View {
    @EnvironmentObject private var model: AppModel
    @State private var search = ""
    @State private var renaming: String?
    @State private var newName = ""
    private let columns = [GridItem(.adaptive(minimum: 78), spacing: 10, alignment: .top)]

    private func matching(_ apps: [String: String]) -> [String] {
        let query = search.trimmingCharacters(in: .whitespaces).lowercased()
        return apps.keys
            .filter { query.isEmpty || $0.lowercased().contains(query) || model.settings.appName($0).lowercased().contains(query) }
            .sorted { model.settings.appName($0).localizedCaseInsensitiveCompare(model.settings.appName($1)) == .orderedAscending }
    }

    var body: some View {
        let shown = matching(model.apps), favorites = Set(model.favorites)
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                section("Favorites", shown.filter(favorites.contains), isFavorite: true)
                section("All apps", shown.filter { !favorites.contains($0) })
                section("Hidden on the TV", matching(model.hiddenApps).filter { model.apps[$0] == nil }, isHidden: true)
                if !model.apps.isEmpty {
                    Text("Touch and hold an app to close, hide or rename it.").font(.footnote).foregroundColor(.quiet)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(16)
        }
        .overlay {
            if model.apps.isEmpty {
                VStack(spacing: 10) {
                    Image(systemName: "square.grid.2x2").font(.largeTitle)
                    Text(model.isOnline ? "Reading the TV's apps…" : "Connect to a TV to see its apps.")
                }
                .foregroundColor(.quiet)
            }
        }
        .searchable(text: $search, placement: .navigationBarDrawer(displayMode: .always), prompt: "Search apps")
        .autocorrectionDisabled()
        .refreshable { model.loadApps() }
        .pageStyle("Apps")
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
            VStack(alignment: .leading, spacing: 12) {
                Text(title).font(.headline).foregroundColor(.ink).accessibilityAddTraits(.isHeader)
                LazyVGrid(columns: columns, spacing: 16) {
                    ForEach(packages, id: \.self) { package in
                        let name = model.settings.appName(package)
                        Button {
                            if isHidden { model.setHidden(package, false) } else { model.launch(package) }
                        } label: {
                            VStack(spacing: 7) {
                                AppBadge(package: package, name: name, size: 62).opacity(isHidden ? 0.4 : 1)
                                Text(name).font(.caption).foregroundColor(isHidden ? .quiet : .ink).lineLimit(2).multilineTextAlignment(.center)
                            }
                            .frame(maxWidth: .infinity)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(TileButtonStyle())
                        .contextMenu { actions(package, isFavorite: isFavorite, isHidden: isHidden) }
                        .accessibilityHint(isHidden ? "Shows this app on the TV again" : "Opens on the TV")
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func actions(_ package: String, isFavorite: Bool, isHidden: Bool) -> some View {
        if isHidden {
            Button { model.setHidden(package, false) } label: { Label("Show on the TV", systemImage: "eye") }
        } else {
            Button { model.launch(package) } label: { Label("Open", systemImage: "play") }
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
