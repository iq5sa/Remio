import ReplayKit
import SwiftUI

/// Shows this iPhone's screen on the TV. iOS asks before it starts, and the same key stops it.
struct MirrorKey: View {
    @EnvironmentObject private var model: AppModel
    @State private var isOn = UIScreen.main.isCaptured

    var body: some View {
        Image(systemName: "rectangle.on.rectangle").font(.system(size: 18, weight: .bold))
            .foregroundColor(isOn ? .onStrong : .ink)
            .frame(width: 48, height: 48)
            .background(Block(color: isOn ? .strong : .mint))
            .overlay {
                // A broadcast that runs can always be stopped, also without a TV.
                if let problem = model.mirrorProblem, !isOn {
                    Button { model.say(problem, isError: true) } label: { Color.clear.contentShape(Circle()) }
                } else {
                    BroadcastButton { model.awaitBroadcast() }
                }
            }
            .accessibilityElement(children: .contain)
            .onReceive(NotificationCenter.default.publisher(for: UIScreen.capturedDidChangeNotification)) { _ in
                isOn = UIScreen.main.isCaptured
            }
    }
}

/// The system's own button, without its picture. Apps can't start a broadcast in any other way.
private struct BroadcastButton: UIViewRepresentable {
    let pressed: () -> Void

    final class Coordinator {
        var pressed: () -> Void = {}
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> RPSystemBroadcastPickerView {
        let view = RPSystemBroadcastPickerView(frame: CGRect(x: 0, y: 0, width: 48, height: 48))
        view.preferredExtension = Self.broadcaster
        view.showsMicrophoneButton = false
        let coordinator = context.coordinator
        for case let button as UIButton in view.subviews {
            button.setImage(nil, for: .normal)
            button.frame = view.bounds
            button.autoresizingMask = [.flexibleWidth, .flexibleHeight]
            button.accessibilityLabel = "Mirror this iPhone"
            button.addAction(UIAction { _ in
                Haptic.tap()
                coordinator.pressed()
            }, for: .touchUpInside)
        }
        return view
    }

    func updateUIView(_ view: RPSystemBroadcastPickerView, context: Context) { context.coordinator.pressed = pressed }

    /// Signing with another Apple account changes the name, so look it up.
    private static let broadcaster: String? = {
        guard let folder = Bundle.main.builtInPlugInsURL,
              let files = try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil) else { return nil }
        return files.first { $0.pathExtension == "appex" }.flatMap { Bundle(url: $0)?.bundleIdentifier }
    }()
}
