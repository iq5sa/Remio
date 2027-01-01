#if canImport(Network)
import Foundation
import Network

/// A TCP connection to the TV.
public final class NetworkStream: ByteStream, @unchecked Sendable {
    private let connection: NWConnection
    private let queue = DispatchQueue(label: "remio.network")
    private let timeout: Double
    private var starting: CheckedContinuation<Void, Error>?  // Only touched on the queue.
    private var closed = false

    public init(host: String, port: UInt16, timeout: Double = 8) {
        let options = NWProtocolTCP.Options()
        options.noDelay = true  // Key presses are tiny and must leave at once.
        options.enableKeepalive = true
        options.keepaliveIdle = 15
        let parameters = NWParameters(tls: nil, tcp: options)
        parameters.prohibitedInterfaceTypes = [.cellular]
        connection = NWConnection(host: NWEndpoint.Host(host), port: NWEndpoint.Port(rawValue: port) ?? 5555, using: parameters)
        self.timeout = timeout
    }

    public func start() async throws {
        try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
            queue.async { [self] in
                if closed { return continuation.resume(throwing: TvError("The TV disconnected.")) }
                starting = continuation
                connection.stateUpdateHandler = { [weak self] in self?.changed($0) }
                connection.start(queue: queue)
                queue.asyncAfter(deadline: .now() + timeout) { [weak self] in
                    self?.finishStart(TvError("The TV can't be reached. Check that it is on and on the same Wi-Fi, and that "
                        + "Remio may use the local network in Settings > Privacy & Security > Local Network."))
                }
            }
        }
    }

    private func changed(_ state: NWConnection.State) {
        switch state {
        case .ready:
            finishStart(nil)
        case .waiting(.posix(.ECONNREFUSED)), .failed(.posix(.ECONNREFUSED)):
            finishStart(TvError("The TV is there, but debugging is off. Turn it on in the TV's Developer options."))
        case .failed(let error):
            finishStart(TvError("Could not connect: \(error.localizedDescription)"))
        case .cancelled:
            finishStart(TvError("The TV disconnected."))
        default:
            break  // Also while iOS is still asking about the local network.
        }
    }

    private func finishStart(_ problem: TvError?) {
        guard let starting else { return }
        self.starting = nil
        if let problem {
            connection.cancel()
            starting.resume(throwing: problem)
        } else {
            starting.resume()
        }
    }

    public func send(_ data: Data) { connection.send(content: data, completion: .contentProcessed { _ in }) }

    public func receive() async throws -> Data {
        try await withCheckedThrowingContinuation { continuation in
            connection.receive(minimumIncompleteLength: 1, maximumLength: 256 * 1024) { data, _, _, error in
                if let data, !data.isEmpty {
                    continuation.resume(returning: data)
                } else if let error {
                    continuation.resume(throwing: error)
                } else {
                    continuation.resume(returning: Data())
                }
            }
        }
    }

    public func close() {
        queue.async { [self] in
            closed = true
            connection.cancel()
        }
    }
}

/// Passes on the first answer and ignores later ones. Only used on one queue.
private final class FirstAnswer: @unchecked Sendable {
    private var continuation: CheckedContinuation<Bool, Never>?
    init(_ continuation: CheckedContinuation<Bool, Never>) { self.continuation = continuation }

    func give(_ answer: Bool) {
        continuation?.resume(returning: answer)
        continuation = nil
    }
}

public enum LocalNetwork {
    /// This phone's address on the Wi-Fi.
    public static func wifiAddress() -> String? {
        var list: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&list) == 0 else { return nil }
        defer { freeifaddrs(list) }
        for entry in sequence(first: list, next: { $0?.pointee.ifa_next }) {
            guard let found = entry?.pointee, let address = found.ifa_addr, address.pointee.sa_family == UInt8(AF_INET),
                  String(cString: found.ifa_name) == "en0" else { continue }
            var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            if getnameinfo(address, socklen_t(address.pointee.sa_len), &host, socklen_t(host.count), nil, 0, NI_NUMERICHOST) == 0 {
                return String(cString: host)
            }
        }
        return nil
    }

    /// Addresses on this Wi-Fi where the ADB port is open.
    public static func findTvs() async throws -> [String] {
        guard let own = wifiAddress(), let dot = own.lastIndex(of: ".") else {
            throw TvError("Connect this iPhone to the same Wi-Fi as the TV first.")
        }
        let base = own[...dot]
        var hosts = (1...254).map { "\(base)\($0)" }.filter { $0 != own }[...]
        return await withTaskGroup(of: String?.self) { group in
            var found: [String] = []
            func addNext() {
                guard let host = hosts.popFirst() else { return }
                group.addTask {
                    let stream = NetworkStream(host: host, port: 5555, timeout: 1)
                    defer { stream.close() }
                    return (try? await stream.start()) == nil ? nil : host
                }
            }
            for _ in 0..<48 { addNext() }
            for await host in group {
                if let host { found.append(host) }
                addNext()
            }
            return found.sorted { $0.compare($1, options: .numeric) == .orderedAscending }
        }
    }

    /// False only when the server's certificate is the problem. Otherwise the player can show what is wrong.
    public static func trustsCertificate(of url: URL) async -> Bool {
        guard let host = url.host, let port = NWEndpoint.Port(rawValue: UInt16(clamping: url.port ?? 443)) else { return true }
        let connection = NWConnection(host: NWEndpoint.Host(host), port: port, using: .tls)
        let queue = DispatchQueue(label: "remio.certificate")
        let trusted: Bool = await withCheckedContinuation { continuation in
            let answer = FirstAnswer(continuation)
            connection.stateUpdateHandler = { state in
                switch state {
                case .ready: answer.give(true)
                case .waiting(.tls), .failed(.tls): answer.give(false)
                case .failed, .cancelled: answer.give(true)
                default: break
                }
            }
            connection.start(queue: queue)
            queue.asyncAfter(deadline: .now() + 6) { answer.give(true) }
        }
        connection.cancel()
        return trusted
    }
}
#endif
