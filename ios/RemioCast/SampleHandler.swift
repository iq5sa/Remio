import ImageIO
import RemioKit
import ReplayKit

/// iOS runs this while it broadcasts the screen, also when Remio itself is closed.
final class SampleHandler: RPBroadcastSampleHandler {
    private var caster: ScreenCaster?

    override func broadcastStarted(withSetupInfo setupInfo: [String: NSObject]?) {
        do {
            let caster = try ScreenCaster()
            caster.onEnd = { [weak self] problem in
                DispatchQueue.main.async {
                    self?.caster?.stop()
                    self?.finishBroadcastWithError(NSError(domain: "Remio", code: 1, userInfo: [NSLocalizedDescriptionKey: problem.message]))
                }
            }
            caster.begin()
            self.caster = caster
        } catch {
            finishBroadcastWithError(NSError(domain: "Remio", code: 1, userInfo: [NSLocalizedDescriptionKey: error.localizedDescription]))
        }
    }

    override func broadcastFinished() {
        caster?.stop()
        caster = nil
    }

    override func processSampleBuffer(_ sampleBuffer: CMSampleBuffer, with sampleBufferType: RPSampleBufferType) {
        guard CMSampleBufferDataIsReady(sampleBuffer) else { return }
        switch sampleBufferType {
        case .video:
            let turned = CMGetAttachment(sampleBuffer, key: RPVideoSampleOrientationKey as CFString, attachmentModeOut: nil) as? NSNumber
            autoreleasepool {
                caster?.show(sampleBuffer, orientation: turned.flatMap { CGImagePropertyOrientation(rawValue: $0.uint32Value) } ?? .up)
            }
        case .audioApp:
            autoreleasepool { caster?.play(sampleBuffer) }
        default:
            break  // Never the microphone
        }
    }
}
