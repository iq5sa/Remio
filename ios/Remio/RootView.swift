import RemioKit
import SwiftUI

enum Page: String, Hashable, CaseIterable {
    case extra, apps, send, scenes, device

    var title: String {
        switch self {
        case .extra: return "Extra buttons"
        case .apps: return "Apps"
        case .send: return "Type & send"
        case .scenes: return "Scenes"
        case .device: return "TV details"
        }
    }

    var symbol: String {
        switch self {
        case .extra: return "ellipsis.circle"
        case .apps: return "square.grid.2x2"
        case .send: return "keyboard"
        case .scenes: return "wand.and.stars"
        case .device: return "info.circle"
        }
    }
}

struct RootView: View {
    @EnvironmentObject private var model: AppModel
    @State private var pages: [Page] = []
    @State private var choosingTv = false
    @State private var greeted = false

    var body: some View {
        VStack(spacing: 0) {
            NavigationStack(path: $pages) {
                RemoteView(pages: $pages)
                    .toolbar { toolbar }
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbarBackground(Color.ground, for: .navigationBar)
                    .toolbarBackground(.visible, for: .navigationBar)
                    .navigationDestination(for: Page.self) { page in
                        Group {
                            switch page {
                            case .extra: ExtraView(pages: $pages)
                            case .apps: AppsView()
                            case .send: SendView()
                            case .scenes: ScenesView()
                            case .device: DeviceView()
                            }
                        }
                        .navigationTitle(page.title)
                        .background(Color.ground.ignoresSafeArea())
                        .toolbarBackground(Color.ground, for: .navigationBar)
                        .toolbarBackground(.visible, for: .navigationBar)
                    }
            }
            NowPlayingBar()
        }
        .background(Color.card.ignoresSafeArea())
        .overlay(alignment: .top) { NoteView().padding(.top, 50) }
        .sheet(isPresented: $choosingTv) { ConnectView().preferredColorScheme(model.settings.look.scheme) }
        .onAppear {
            #if DEBUG
            if let page = Demo.page {
                model.showDemo()
                pages = Page(rawValue: page).map { [$0] } ?? []
                model.settings.touchpad = page == "touchpad"
                choosingTv = page == "connect"
                greeted = true
            }
            #endif
            if !greeted, model.settings.devices.isEmpty { choosingTv = true }
            greeted = true
        }
    }

    @ToolbarContentBuilder private var toolbar: some ToolbarContent {
        ToolbarItem(placement: .principal) {
            Button { choosingTv = true } label: {
                HStack(spacing: 5) {
                    Text(model.heading).lineLimit(1)
                    Image(systemName: "chevron.down").font(.caption2)
                }
                .font(.headline)
                .foregroundColor(model.isOnline ? .ink : .errorRed)
            }
            .accessibilityHint("Choose a TV")
        }
        ToolbarItem(placement: .navigationBarTrailing) {
            Menu {
                ForEach(Page.allCases.filter { $0 != .extra }, id: \.self) { page in
                    Button { pages = [page] } label: { Label(page.title, systemImage: page.symbol) }
                }
                Divider()
                Button { choosingTv = true } label: { Label("Choose a TV", systemImage: "tv") }
                Picker("Look", selection: $model.settings.look) {
                    ForEach(Look.allCases, id: \.self) { Text($0.name) }
                }
            } label: {
                Image(systemName: "ellipsis").frame(width: 32, height: 32).contentShape(Rectangle())
            }
            .accessibilityLabel("Apps, scenes and more")
        }
    }
}

/// A short message that goes away by itself, or when tapped.
struct NoteView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        ZStack {
            if let note = model.note {
                Text(note.text)
                    .font(.subheadline)
                    .multilineTextAlignment(.center)
                    .foregroundColor(note.isError ? .white : .onInk)
                    .padding(.horizontal, 18)
                    .padding(.vertical, 10)
                    .background(RoundedRectangle(cornerRadius: 18).fill(note.isError ? Color(red: 0.7, green: 0.15, blue: 0.12) : .ink))
                    .padding(.horizontal, 24)
                    .onTapGesture { model.dismissNote() }
                    .transition(.opacity)
            }
        }
        .animation(.easeOut(duration: 0.2), value: model.note)
    }
}
