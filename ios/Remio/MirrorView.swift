import RemioKit
import SwiftUI

/// Gets the TV ready for Screen Mirroring. iOS lets only the user start it, from Control Center.
struct MirrorView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    @State private var isOpening = false
    @State private var receiver: Tv.Receiver?

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    step(1, "Get the TV ready", "This opens AirPlay on the TV, over whatever is playing.") {
                        Button(action: open) {
                            HStack(spacing: 8) {
                                if isOpening { ProgressView() }
                                Text(receiver == nil ? "Open AirPlay on the TV" : "Open it again").frame(maxWidth: .infinity)
                            }
                        }
                        .buttonStyle(PillButtonStyle(strong: receiver == nil))
                        .disabled(isOpening || !model.isOnline)
                        result
                    }
                    step(2, "Open Control Center", "Swipe down from the top right corner of this iPhone. "
                         + "If it has a Home button, swipe up from the bottom.")
                    step(3, "Start mirroring", "Tap Screen Mirroring, then choose your TV. If the TV shows a code, enter it here.")
                    Text("To stop, open Control Center again, then tap Screen Mirroring and Stop Mirroring. The iPhone and the TV "
                         + "must be on the same Wi-Fi. Netflix and some other apps don't allow mirroring, so their videos stay black.")
                        .font(.footnote).foregroundColor(.quiet).padding(.horizontal, 4)
                }
                .padding(16)
            }
            .background(Color.ground.ignoresSafeArea())
            .navigationTitle("Mirror with AirPlay")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Done") { dismiss() } }
            .overlay(alignment: .bottom) { NoteView().padding(.bottom, 24) }
        }
    }

    @ViewBuilder private var result: some View {
        if !model.isOnline {
            Text("No TV is connected yet.").font(.subheadline).foregroundColor(.powerRed)
        } else if case .opened = receiver {
            Label("The TV is ready", systemImage: "checkmark.circle.fill").font(.subheadline).foregroundColor(.online)
        } else if receiver == .inStore {
            Text("Remio found no AirPlay app on this TV. If the TV has AirPlay in its settings, turn it on there. Otherwise, choose "
                 + "Install on the TV to get the free AirPlay Receiver, then tap Open it again.")
                .font(.subheadline).foregroundColor(.ink)
        }
    }

    private func step(_ number: Int, _ title: String, _ text: String,
                      @ViewBuilder more: () -> some View = { EmptyView() }) -> some View {
        HStack(alignment: .top, spacing: 14) {
            Text("\(number)").font(.headline).foregroundColor(.onSun)
                .frame(width: 34, height: 34).background(Circle().fill(Color.sun))
            VStack(alignment: .leading, spacing: 10) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(title).font(.headline).foregroundColor(.ink)
                    Text(text).font(.subheadline).foregroundColor(.quiet)
                }
                more()
            }
        }
        .cardStyle()
    }

    private func open() {
        isOpening = true
        model.act { tv in
            defer { isOpening = false }
            receiver = try await tv.openReceiver()
        }
    }
}
