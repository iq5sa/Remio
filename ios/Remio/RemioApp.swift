import SwiftUI

@main
struct RemioApp: App {
    @StateObject private var model = AppModel()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(model)
                .preferredColorScheme(model.settings.look.scheme)
                .tint(.brand)
        }
        .onChange(of: phase) { model.phaseChanged(active: $0 == .active, background: $0 == .background) }
    }
}
