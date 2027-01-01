import Foundation

/// A plain two-way connection. Sending never waits; a problem shows up in `receive`.
public protocol ByteStream: AnyObject, Sendable {
    func start() async throws
    func send(_ data: Data)
    /// The next bytes, or empty data when the other side closed.
    func receive() async throws -> Data
    /// Also ends a `receive` that is still waiting.
    func close()
}

/// A connection to the ADB service on a TV. Several commands can run at once.
public actor AdbConnection {
    private final class Channel {
        let discards: Bool
        var remote: UInt32 = 0
        var chunks: [Data] = []
        var closed = false
        var problem: TvError?
        var writable = false
        var opener: CheckedContinuation<Void, Error>?
        var reader: CheckedContinuation<Data?, Error>?
        var writers: [CheckedContinuation<Void, Error>] = []

        init(discards: Bool) { self.discards = discards }
    }

    private let stream: ByteStream
    private var buffer = Data()
    private var channels: [UInt32: Channel] = [:]
    private var lastID: UInt32 = 0
    private var payloadLimit = 4096
    private var problem: TvError?
    private var deadline: Task<Void, Never>?

    public private(set) var model = ""
    public private(set) var features: Set<String> = []
    public var isOpen: Bool { problem == nil }

    public init(stream: ByteStream) { self.stream = stream }

    // MARK: Connecting

    /// `onApproval` is called when the TV shows its "Allow debugging?" question.
    public func connect(signer: AdbSigner, timeout: Double = 10, approvalTimeout: Double = 60,
                        onApproval: @Sendable () -> Void = {}) async throws {
        do {
            try await stream.start()
            setDeadline(timeout, "The TV did not answer in time. Check that it is on and on the network.")
            send(.connect, AdbMessage.version, UInt32(AdbMessage.maxPayload), Data("host::features=shell_v2,cmd\0".utf8))
            var signed = false, asked = false
            while true {
                let message: AdbMessage
                do {
                    message = try await next()
                } catch where asked && problem == nil {
                    throw TvError("The TV did not allow this phone. Connect again and choose Allow on the TV.")
                }
                switch message.command {
                case .connect:
                    deadline?.cancel()
                    accept(message)
                    Task { await self.pump() }
                    return
                case .startTLS:
                    throw TvError("This port needs a pairing code, which this app can't use yet. "
                                  + "Connect to the TV's address with port 5555.")
                case .auth where message.arg0 == 1 && !signed:
                    signed = true
                    send(.auth, 2, 0, try signer.sign(message.payload))
                case .auth where message.arg0 == 1 && !asked:
                    asked = true
                    setDeadline(approvalTimeout, "The TV is asking for permission. Accept the request on the TV, "
                                + "then connect again.")
                    send(.auth, 3, 0, signer.publicKey)
                    onApproval()
                default:
                    continue
                }
            }
        } catch {
            fail(error)
            throw problem ?? error
        }
    }

    private func accept(_ message: AdbMessage) {
        payloadLimit = max(1, min(Int(message.arg1), AdbMessage.maxPayload))
        let banner = String(decoding: message.payload, as: UTF8.self)
        model = banner.firstMatch("ro\\.product\\.model=([^;\\x00]*)")?[1] ?? ""
        features = Set((banner.firstMatch("features=([^;\\x00]*)")?[1] ?? "").split(separator: ",").map(String.init))
    }

    private func setDeadline(_ seconds: Double, _ text: String) {
        deadline?.cancel()
        deadline = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(seconds * 1e9))
            if !Task.isCancelled { await self?.fail(TvError(text)) }
        }
    }

    public func close() { fail(TvError("The TV disconnected.")) }

    private func fail(_ error: Error) {
        guard problem == nil else { return }
        let found = error as? TvError ?? TvError("The TV disconnected.")
        problem = found
        deadline?.cancel()
        stream.close()
        for id in Array(channels.keys) { end(id, found) }
    }

    // MARK: Messages

    private func send(_ command: AdbMessage.Command, _ arg0: UInt32, _ arg1: UInt32, _ payload: Data = Data()) {
        stream.send(AdbMessage(command: command, arg0: arg0, arg1: arg1, payload: payload).encoded)
    }

    private func next() async throws -> AdbMessage {
        while true {
            if let problem { throw problem }
            if let message = try AdbMessage.take(from: &buffer) { return message }
            let data = try await stream.receive()
            guard !data.isEmpty else { throw TvError("The TV disconnected.") }
            buffer.append(data)
        }
    }

    private func pump() async {
        do {
            while true { handle(try await next()) }
        } catch {
            fail(error)
        }
    }

    private func handle(_ message: AdbMessage) {
        guard let channel = channels[message.arg1] else {
            if message.command == .write { send(.close, message.arg1, message.arg0) }
            return
        }
        switch message.command {
        case .okay:
            if let opener = channel.opener {
                channel.remote = message.arg0
                channel.opener = nil
                channel.writable = true
                opener.resume()
            } else if channel.writers.isEmpty {
                channel.writable = true
            } else {
                channel.writers.removeFirst().resume()  // This one may write now, so the channel stays busy.
            }
        case .write:
            send(.okay, message.arg1, message.arg0)
            if channel.discards { return }
            if let reader = channel.reader {
                channel.reader = nil
                reader.resume(returning: message.payload)
            } else {
                channel.chunks.append(message.payload)
            }
        case .close:
            end(message.arg1, nil)
        default:
            break
        }
    }

    /// What already arrived can still be read afterwards.
    private func end(_ id: UInt32, _ problem: TvError?) {
        guard let channel = channels.removeValue(forKey: id) else { return }
        channel.closed = true
        channel.problem = problem
        let refused = problem ?? TvError("The TV refused this command.")
        channel.opener?.resume(throwing: refused)
        channel.opener = nil
        channel.writers.forEach { $0.resume(throwing: refused) }
        channel.writers = []
        if let problem { channel.reader?.resume(throwing: problem) } else { channel.reader?.resume(returning: nil) }
        channel.reader = nil
    }

    // MARK: Channels

    private func open(_ service: String, discards: Bool = false) async throws -> (UInt32, Channel) {
        if let problem { throw problem }
        lastID += 1
        let id = lastID, channel = Channel(discards: discards)
        channels[id] = channel
        try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
            channel.opener = continuation
            send(.open, id, 0, Data(service.utf8) + [0])
        }
        return (id, channel)
    }

    private func write(_ data: Data, to id: UInt32, _ channel: Channel) async throws {
        var rest = data[...]
        while !rest.isEmpty {
            if channel.closed { throw channel.problem ?? TvError("The TV disconnected.") }
            if channel.writable {
                channel.writable = false
            } else {
                try await withCheckedThrowingContinuation { channel.writers.append($0) }
            }
            send(.write, id, channel.remote, Data(rest.prefix(payloadLimit)))
            rest = rest.dropFirst(payloadLimit)
        }
    }

    private func read(_ channel: Channel) async throws -> Data? {
        if !channel.chunks.isEmpty { return channel.chunks.removeFirst() }
        if let problem = channel.problem { throw problem }
        if channel.closed { return nil }
        return try await withCheckedThrowingContinuation { channel.reader = $0 }
    }

    private func finish(_ id: UInt32, _ channel: Channel, _ problem: TvError? = nil) {
        guard !channel.closed else { return }
        if channel.remote != 0 { send(.close, id, channel.remote) }
        end(id, problem)
    }

    /// Opens a service, and gives up on it alone when it takes too long.
    private func using<Result>(_ service: String, timeout: Double,
                               _ work: (UInt32, Channel) async throws -> Result) async throws -> Result {
        let id = lastID + 1
        let timer = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(timeout * 1e9))
            if !Task.isCancelled { await self?.expire(id) }
        }
        defer { timer.cancel() }
        let (opened, channel) = try await open(service)
        defer { finish(opened, channel) }
        return try await work(opened, channel)
    }

    private func expire(_ id: UInt32) {
        guard let channel = channels[id] else { return }
        finish(id, channel, TvError("The TV did not answer in time. Check that it is on and on the network."))
    }

    // MARK: Services

    /// Everything a service sends until it closes.
    public func output(of service: String, timeout: Double) async throws -> Data {
        try await using(service, timeout: timeout) { _, channel in
            var all = Data()
            while let chunk = try await read(channel) { all.append(chunk) }
            return all
        }
    }

    /// Runs a command and returns what it printed. Fails when the command does.
    public func shell(_ command: String, timeout: Double = 12) async throws -> String {
        guard features.contains("shell_v2") else {
            let output = try await output(of: "shell:" + command, timeout: timeout)
            return String(decoding: output, as: UTF8.self).replacingOccurrences(of: "\r\n", with: "\n").trimmed
        }
        let result = ShellOutput(try await output(of: "shell,v2,raw:" + command, timeout: timeout))
        if result.exitCode != 0 {
            let text = (result.errors.isEmpty ? result.text : result.errors).trimmed
            throw TvError(text.isEmpty ? "The command failed on the TV." : text)
        }
        return result.text.trimmed
    }

    /// Copies a small file to the TV.
    public func push(_ data: Data, to path: String, timeout: Double = 30) async throws {
        try await using("sync:", timeout: timeout) { id, channel in
            func packet(_ name: String, _ number: Int, _ body: Data = Data()) -> Data {
                var packet = Data(name.utf8)
                packet.append(littleEndian: UInt32(truncatingIfNeeded: number))
                return packet + body
            }
            let target = Data("\(path),33188".utf8)  // A normal file, rw-r--r--
            try await write(packet("SEND", target.count, target), to: id, channel)
            var rest = data[...]
            while !rest.isEmpty {
                let part = Data(rest.prefix(64 * 1024))
                try await write(packet("DATA", part.count, part), to: id, channel)
                rest = rest.dropFirst(part.count)
            }
            try await write(packet("DONE", Int(Date().timeIntervalSince1970)), to: id, channel)
            var answer = Data()
            while answer.count < 8 {
                guard let chunk = try await read(channel) else { throw TvError("The TV stopped the copy.") }
                answer.append(chunk)
            }
            if answer.prefix(4) != Data("OKAY".utf8) {
                let reason = String(decoding: answer.dropFirst(8), as: UTF8.self).trimmed
                throw TvError(reason.isEmpty ? "The TV refused the file." : reason)
            }
            try await write(packet("QUIT", 0), to: id, channel)
        }
    }

    private var keyShell: (id: UInt32, channel: Channel)?

    /// Runs a line in a shell that stays open, so key presses are quick and stay in order.
    public func typeInShell(_ line: String) async throws {
        let modern = features.contains("shell_v2")
        if keyShell == nil || keyShell?.channel.closed == true {
            keyShell = try await open(modern ? "shell,v2,raw:" : "shell:", discards: true)
        }
        guard let shell = keyShell else { return }
        var data = Data((line + "\n").utf8)
        if modern {
            var packet = Data([0])  // Standard input
            packet.append(littleEndian: UInt32(data.count))
            data = packet + data
        }
        try await write(data, to: shell.id, shell.channel)
    }
}

/// Takes apart what the newer shell service sends: output, errors and the exit code.
struct ShellOutput {
    private(set) var text = ""
    private(set) var errors = ""
    private(set) var exitCode = 0

    init(_ data: Data) {
        var output = Data(), problems = Data(), at = 0
        while data.count - at >= 5 {
            let size = Int(data.littleEndian(at: at + 1)), start = data.startIndex + at + 5
            guard size <= data.count - at - 5 else { break }
            let body = data[start..<start + size]
            switch data[start - 5] {
            case 1: output.append(body)
            case 2: problems.append(body)
            case 3: exitCode = Int(body.first ?? 0)
            default: break
            }
            at += 5 + size
        }
        text = String(decoding: output, as: UTF8.self)
        errors = String(decoding: problems, as: UTF8.self)
    }
}
