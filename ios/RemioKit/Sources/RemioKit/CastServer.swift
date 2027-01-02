#if canImport(Network)
import Foundation
import Network

/// How Remio and its screen broadcast find each other on the phone.
public enum Cast {
    public static let port: UInt16 = 8899

    /// The running broadcast's secret, or nil when there is none. Only this phone can ask for it.
    public static func secret(port: UInt16 = Cast.port) async -> String? {
        let stream = NetworkStream(host: "127.0.0.1", port: port, timeout: 2)
        defer { stream.close() }
        guard (try? await stream.start()) != nil else { return nil }
        stream.send(Data("GET /secret HTTP/1.1\r\n\r\n".utf8))
        var answer = Data()
        while let part = try? await stream.receive(), !part.isEmpty, answer.count < 4096 { answer.append(part) }
        let secret = String(decoding: answer, as: UTF8.self).components(separatedBy: "\r\n\r\n").last ?? ""
        return secret.firstMatch("^[0-9a-f]{32}$") == nil ? nil : secret
    }

    /// Where the TV finds the picture.
    public static func link(secret: String, host: String, port: UInt16 = Cast.port) -> String {
        "http://\(host):\(port)/\(secret)/iphone.ts"
    }
}

/// Sends the stream to the TV. Everything here runs on one queue.
final class CastServer: @unchecked Sendable {
    private final class Viewer {
        let connection: NWConnection
        var isWatching = false
        var needsKey = true
        var waiting = 0  // Bytes that the Wi-Fi hasn't taken yet
        init(_ connection: NWConnection) { self.connection = connection }
    }

    private static let waitingLimit = 1_500_000  // The broadcast may use little memory.
    private let queue: DispatchQueue
    private let listener: NWListener
    private var viewers: [ObjectIdentifier: Viewer] = [:]
    let secret = (0..<16).map { _ in String(format: "%02x", UInt8.random(in: 0...255)) }.joined()
    /// Someone joined or fell behind, and needs a complete picture.
    var onNeedsKey: () -> Void = {}
    var onFailure: (Error) -> Void = { _ in }

    var hasViewers: Bool { viewers.values.contains { $0.isWatching } }
    var port: UInt16? { listener.port?.rawValue }

    init(port: UInt16, queue: DispatchQueue) throws {
        self.queue = queue
        let options = NWProtocolTCP.Options()
        options.noDelay = true
        options.enableKeepalive = true
        options.keepaliveIdle = 10
        let parameters = NWParameters(tls: nil, tcp: options)
        parameters.allowLocalEndpointReuse = true
        parameters.prohibitedInterfaceTypes = [.cellular]
        listener = try NWListener(using: parameters, on: NWEndpoint.Port(rawValue: port) ?? .any)
    }

    func start() {
        listener.newConnectionHandler = { [weak self] in self?.greet($0) }
        listener.stateUpdateHandler = { [weak self] in if case .failed(let error) = $0 { self?.onFailure(error) } }
        listener.start(queue: queue)
    }

    func stop() {
        listener.cancel()
        viewers.values.forEach { $0.connection.cancel() }
        viewers = [:]
    }

    func send(_ data: Data, isKey: Bool) {
        for viewer in viewers.values where viewer.isWatching {
            if viewer.needsKey {
                guard isKey else { continue }
                viewer.needsKey = false
            }
            if viewer.waiting > Self.waitingLimit {  // Skip ahead instead of falling further behind.
                viewer.needsKey = true
                onNeedsKey()
                continue
            }
            viewer.waiting += data.count
            viewer.connection.send(content: data, completion: .contentProcessed { [weak viewer] _ in viewer?.waiting -= data.count })
        }
    }

    // MARK: Requests

    private func greet(_ connection: NWConnection) {
        guard viewers.count < 8 else { return connection.cancel() }
        let viewer = Viewer(connection)
        viewers[ObjectIdentifier(viewer)] = viewer
        connection.stateUpdateHandler = { [weak self, weak viewer] state in
            switch state {
            case .failed, .cancelled:
                if let viewer { self?.leave(viewer) }
            default:
                break
            }
        }
        connection.start(queue: queue)
        queue.asyncAfter(deadline: .now() + 10) { [weak self, weak viewer] in
            if let viewer, !viewer.isWatching { self?.leave(viewer) }
        }
        read(viewer, Data())
    }

    private func leave(_ viewer: Viewer) {
        viewer.connection.cancel()
        viewers[ObjectIdentifier(viewer)] = nil
    }

    private func read(_ viewer: Viewer, _ before: Data) {
        viewer.connection.receive(minimumIncompleteLength: 1, maximumLength: 8192) { [weak self, weak viewer] data, _, done, error in
            guard let self, let viewer else { return }
            guard error == nil, !done, before.count < 8192 else { return leave(viewer) }
            let request = before + (data ?? Data())
            if viewer.isWatching || request.range(of: Data("\r\n\r\n".utf8)) == nil {
                // While the TV watches, this only notices when it leaves.
                return read(viewer, viewer.isWatching ? Data() : request)
            }
            answer(viewer, String(decoding: request, as: UTF8.self).lines.first ?? "")
        }
    }

    private func answer(_ viewer: Viewer, _ request: String) {
        let parts = request.split(separator: " "), path = parts.count > 1 ? parts[1] : ""
        if path == "/secret", Self.isThisPhone(viewer.connection.endpoint) {
            reply(viewer, "200 OK", "text/plain", secret)
        } else if path == "/\(secret)/iphone.ts", parts[0] == "HEAD" {
            reply(viewer, "200 OK", "video/mp2t", "")
        } else if path == "/\(secret)/iphone.ts", parts[0] == "GET" {
            viewer.isWatching = true
            viewer.connection.send(content: Self.head("200 OK", "video/mp2t"), completion: .contentProcessed { _ in })
            onNeedsKey()
            read(viewer, Data())
        } else {
            reply(viewer, "404 Not Found", "text/plain", "")
        }
    }

    private static func head(_ status: String, _ type: String) -> Data {
        Data("HTTP/1.1 \(status)\r\nContent-Type: \(type)\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n".utf8)
    }

    private func reply(_ viewer: Viewer, _ status: String, _ type: String, _ text: String) {
        viewer.connection.send(content: Self.head(status, type) + Data(text.utf8), contentContext: .finalMessage, isComplete: true,
                               completion: .contentProcessed { [weak self, weak viewer] _ in if let viewer { self?.leave(viewer) } })
    }

    private static func isThisPhone(_ endpoint: NWEndpoint) -> Bool {
        guard case .hostPort(let host, _) = endpoint else { return false }
        switch host {
        case .ipv4(let address): return address.isLoopback
        case .ipv6(let address): return address.isLoopback || address.asIPv4?.isLoopback == true
        default: return false
        }
    }
}
#endif
