import RemioKit
import SwiftUI

enum Page: String, Hashable, CaseIterable {
    case remote, apps, send, scenes, more

    var name: String { self == .send ? "Type" : rawValue.capitalized }
    var symbol: String {
        switch self {
        case .remote: return "appletvremote.gen4.fill"
        case .apps: return "square.grid.2x2.fill"
        case .send: return "keyboard.fill"
        case .scenes: return "wand.and.stars"
        case .more: return "ellipsis"
        }
    }
}

struct RootView: View {
    @EnvironmentObject private var model: AppModel
    @State private var page = Page.remote
    @State private var choosingTv = false
    @State private var playerOpen = false
    @State private var mirroring = false
    @State private var greeted = false

    var body: some View {
        ZStack {
            TabView(selection: $page) {
                RemoteView(page: $page, choosingTv: $choosingTv) { playerOpen = true }
                    .safeAreaInset(edge: .bottom, spacing: 0) { Color.clear.frame(height: Dock.room) }
                    .toolbar(.hidden, for: .tabBar).tag(Page.remote)
                NavigationStack { AppsView() }.toolbar(.hidden, for: .tabBar).tag(Page.apps)
                NavigationStack { SendView() }.toolbar(.hidden, for: .tabBar).tag(Page.send)
                NavigationStack { ScenesView() }.toolbar(.hidden, for: .tabBar).tag(Page.scenes)
                NavigationStack { MoreView(choosingTv: $choosingTv, mirroring: $mirroring) }.toolbar(.hidden, for: .tabBar).tag(Page.more)
            }
            VStack {
                Spacer()
                Dock(page: $page)
            }
            .ignoresSafeArea(.keyboard)  // The tabs stay behind the keyboard.
        }
        .overlay(alignment: .top) { NoteView().padding(.top, 54) }
        .sheet(isPresented: $choosingTv) { ConnectView().preferredColorScheme(model.settings.look.scheme) }
        .sheet(isPresented: $playerOpen) { PlayerSheet().preferredColorScheme(model.settings.look.scheme) }
        .sheet(isPresented: $mirroring) { MirrorView().preferredColorScheme(model.settings.look.scheme) }
        .onAppear {
            #if DEBUG
            if let demo = Demo.page { return show(demo: demo) }
            #endif
            if !greeted, model.settings.devices.isEmpty { choosingTv = true }
            greeted = true
        }
    }

    #if DEBUG
    private func show(demo: String) {
        guard !greeted else { return }
        greeted = true
        model.showDemo()
        model.settings.touchpad = demo == "touchpad"
        page = Page(rawValue: demo) ?? .remote
        choosingTv = demo == "connect"
        mirroring = demo == "mirror"
        if demo == "player" {
            Task {
                try? await Task.sleep(nanoseconds: 1_500_000_000)  // Once the pretend TV has answered
                playerOpen = true
            }
        }
    }
    #endif
}

/// The floating tabs.
struct Dock: View {
    /// The height that pages keep free for it.
    static let room: CGFloat = 68
    @Binding var page: Page

    var body: some View {
        HStack(spacing: 0) {
            ForEach(Page.allCases, id: \.self) { item in
                Button {
                    Haptic.tap()
                    page = item
                } label: {
                    Image(systemName: item.symbol).font(.system(size: 20, weight: .semibold))
                        .foregroundColor(page == item ? .onStrong : .ink)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .background { if page == item { Capsule().fill(Color.strong) } }
                        .contentShape(Rectangle())
                }
                .accessibilityLabel(item.name)
                .accessibilityAddTraits(page == item ? .isSelected : [])
            }
        }
        .padding(6)
        .frame(height: 58)
        .background(Capsule().fill(Color.card).shadow(color: .black.opacity(0.12), radius: 10, y: 3))
        .overlay(Capsule().strokeBorder(Color.hairline))
        .padding(.horizontal, 20)
        .padding(.bottom, 6)
    }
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
