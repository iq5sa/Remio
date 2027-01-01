import RemioKit
import SwiftUI

enum Page: String, Hashable {
    case remote, apps, send, scenes, more
}

struct RootView: View {
    @EnvironmentObject private var model: AppModel
    @State private var page = Page.remote
    @State private var choosingTv = false
    @State private var playerOpen = false
    @State private var greeted = false

    var body: some View {
        TabView(selection: $page) {
            RemoteView(page: $page, choosingTv: $choosingTv)
                .safeAreaInset(edge: .bottom, spacing: 0) { player }
                .tabItem { Label("Remote", systemImage: "appletvremote.gen4.fill") }.tag(Page.remote)
            NavigationStack { AppsView().safeAreaInset(edge: .bottom, spacing: 0) { player } }
                .tabItem { Label("Apps", systemImage: "square.grid.2x2.fill") }.tag(Page.apps)
            NavigationStack { SendView() }
                .tabItem { Label("Type", systemImage: "keyboard.fill") }.tag(Page.send)
            NavigationStack { ScenesView() }
                .tabItem { Label("Scenes", systemImage: "wand.and.stars") }.tag(Page.scenes)
            NavigationStack { MoreView(choosingTv: $choosingTv) }
                .tabItem { Label("More", systemImage: "ellipsis.circle.fill") }.tag(Page.more)
        }
        .overlay(alignment: .top) { NoteView().padding(.top, 54) }
        .sheet(isPresented: $choosingTv) { ConnectView().preferredColorScheme(model.settings.look.scheme) }
        .sheet(isPresented: $playerOpen) { PlayerSheet().preferredColorScheme(model.settings.look.scheme) }
        .onAppear {
            #if DEBUG
            if let demo = Demo.page { return show(demo: demo) }
            #endif
            if !greeted, model.settings.devices.isEmpty { choosingTv = true }
            greeted = true
        }
    }

    private var player: some View {
        PlayerBar { playerOpen = true }.padding(.horizontal, 12).padding(.bottom, 8)
    }

    #if DEBUG
    private func show(demo: String) {
        guard !greeted else { return }
        greeted = true
        model.showDemo()
        model.settings.touchpad = demo == "touchpad"
        page = Page(rawValue: demo) ?? .remote
        choosingTv = demo == "connect"
        if demo == "player" {
            Task {
                try? await Task.sleep(nanoseconds: 1_500_000_000)  // Once the pretend TV has answered
                playerOpen = true
            }
        }
    }
    #endif
}

/// A short message that goes away by itself, or when tapped.
struct NoteView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        ZStack {
            if let note = model.note {
                HStack(spacing: 10) {
                    Image(systemName: note.isError ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                        .foregroundColor(note.isError ? .powerRed : .brand)
                    Text(note.text).font(.subheadline).foregroundColor(.ink)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 12)
                .background(RoundedRectangle(cornerRadius: 18, style: .continuous).fill(Color.card))
                .overlay(RoundedRectangle(cornerRadius: 18, style: .continuous).strokeBorder(Color.hairline))
                .shadow(color: .black.opacity(0.2), radius: 12, y: 4)
                .padding(.horizontal, 20)
                .onTapGesture { model.dismissNote() }
                .transition(.opacity)
            }
        }
        .animation(.easeOut(duration: 0.2), value: model.note)
    }
}
