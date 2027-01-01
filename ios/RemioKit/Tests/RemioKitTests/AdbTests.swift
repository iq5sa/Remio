import XCTest
@testable import RemioKit

/// A throwaway key made for this test, and what Google's own `adb pubkey` says about it.
private let samplePKCS1 = "MIIBCgKCAQEArZ0TCzcGMSgxhGfgA+ZgkNDRUIQKB4H6RbDQpdGGLIGbtDDUwsmmt6ysrPZ1Bs7NyUay1faA+4SA6Iu7BfJHaoggyN9AY8sArDwBDslCpFPXbVSkOKyjnpl7H90A51abpZua34GP8qNk+2fmRMaCRfZtC9SiTHSsA53pEeaLPJ5BiJr8xcOMwRxbwoedIOLGqILLOy960xziD7q0S3TGc3Hyht60dWhsvv45TnFvOoB+OR0Sy6BFHSQomn9LOlHo698ElaK1Yikj51aMcSndQ+jrqNLllCWhvxw8T3m9592O00OcMpmDALBsfpcKpm0t9qLMHUbn+pdywmWbZdP3qwIDAQAB"
private let sampleAndroid = "QAAAAP20IBqr99Nlm2XCcpf650YdzKL2LW2mCpd+bLAAg5kynEPTjt3nvXlPPBy/oSWU5dKo6+hD3SlxjFbnIylitaKVBN/r6FE6S3+aKCQdRaDLEh05foA6b3FOOf6+bGh1tN6G8nFzxnRLtLoP4hzTei87y4KoxuIgnYfCWxzBjMPF/JqIQZ48i+YR6Z0DrHRMotQLbfZFgsZE5mf7ZKPyj4Hfmpulm1bnAN0fe5meo6w4pFRt11OkQskOATysAMtjQN/IIIhqR/IFu4vogIT7gPbVskbJzc4GdfasrKy3psnC1DC0m4EshtGl0LBF+oEHCoRQ0dCQYOYD4GeEMSgxBjcLE52t4LjoEYur78nKbVFbG9+ScHYSTtD/Ltzho6+wOwX+vShWTgLkvXrGV9ceyDZWnkd2xv3yjmGeJfdD9s1kvb/ykDukJ6OK2cROSzDJKSCN+QXMy+yWjVSexEHtxHQDUzO3Q6S2ew3FUm/Ipi2EWFe6ytqG/H6XEXbWSf9iVKqs3zUdJSxN4lCi/TCGFyZRQm9vGqNdYTy+aPhIEWjR9B+7W38fI7jxTLOFk+YVF/y6RcK0vbMKgyIihapOpukA1smT7wpdOOHrbjA1uh+lDSdM+nA682aP8ICzFLXdeTP5Qt25rYys3o3nenM4dKYY9M0cilR8wNJV5baZNaN77VUgGAEAAQA="

private struct FakeSigner: AdbSigner {
    let publicKey = Data("KEY\0".utf8)
    func sign(_ token: Data) throws -> Data { Data("signed:".utf8) + token }
}

/// The TV's side of the protocol, in memory.
private final class FakeDaemon: ByteStream, @unchecked Sendable {
    enum Door { case open, known, asks, refuses, silent, tls }

    let door: Door
    var features = "shell_v2,cmd"
    var maxPayload: UInt32 = 4096
    private let lock = NSLock()
    private var input = Data(), inbox: [Data] = [], closed = false
    private var waiting: CheckedContinuation<Data, Error>?
    private var services: [UInt32: String] = [:]
    private var received: [UInt32: Data] = [:]
    private var unacknowledged: Set<UInt32> = []
    private(set) var faults: [String] = []
    private(set) var typed = Data()
    private(set) var synced = Data()
    private(set) var signature = Data()
    private(set) var largest = 0

    init(_ door: Door = .open) { self.door = door }

    func start() async throws {}

    func close() {
        lock.withLock {
            closed = true
            waiting?.resume(returning: Data())
            waiting = nil
        }
    }

    func receive() async throws -> Data {
        try await withCheckedThrowingContinuation { continuation in
            lock.withLock {
                if !inbox.isEmpty { continuation.resume(returning: inbox.removeFirst()) }
                else if closed { continuation.resume(returning: Data()) }
                else { waiting = continuation }
            }
        }
    }

    func send(_ data: Data) {
        lock.withLock {
            input.append(data)
            while let message = try? AdbMessage.take(from: &input) { handle(message) }
        }
    }

    private func reply(_ command: AdbMessage.Command, _ a: UInt32, _ b: UInt32, _ payload: Data = Data()) {
        // In small pieces, as a network may deliver it.
        var rest = AdbMessage(command: command, arg0: a, arg1: b, payload: payload).encoded[...]
        while !rest.isEmpty {
            let piece = Data(rest.prefix(700))
            rest = rest.dropFirst(700)
            if let waiting { self.waiting = nil; waiting.resume(returning: piece) } else { inbox.append(piece) }
        }
    }

    private func welcome() {
        reply(.connect, AdbMessage.version, maxPayload,
              Data("device::ro.product.name=x;ro.product.model=Pretend TV;features=\(features)".utf8))
    }

    private func handle(_ message: AdbMessage) {
        switch message.command {
        case .connect:
            switch door {
            case .open: welcome()
            case .silent: break
            case .tls: reply(.startTLS, 0x0100_0000, 0)
            default: reply(.auth, 1, 0, Data(repeating: 7, count: 20))
            }
        case .auth where message.arg0 == 2:
            signature = message.payload
            if door == .known { welcome() } else { reply(.auth, 1, 0, Data(repeating: 8, count: 20)) }
        case .auth where message.arg0 == 3:
            if door == .asks { welcome() } else { closed = true; waiting?.resume(returning: Data()); waiting = nil }
        case .open: opened(message)
        case .write:
            largest = max(largest, message.payload.count)
            if unacknowledged.contains(message.arg0) { faults.append("wrote before the last piece was accepted") }
            received[message.arg0, default: Data()].append(message.payload)
            reply(.okay, message.arg1, message.arg0)
            written(message)
        default: break
        }
    }

    private func opened(_ message: AdbMessage) {
        let id = message.arg0, service = String(decoding: message.payload.dropLast(), as: UTF8.self)
        services[id] = service
        func answer(_ parts: [Data]) {
            reply(.okay, id + 100, id)
            parts.forEach { reply(.write, id + 100, id, $0) }
            reply(.close, id + 100, id)
        }
        func packet(_ kind: UInt8, _ text: String) -> Data {
            var data = Data([kind])
            data.append(littleEndian: UInt32(text.utf8.count))
            return data + Data(text.utf8)
        }
        switch service {
        case "shell,v2,raw:echo": answer([packet(1, "hel"), packet(1, "lo\n") + packet(3, "\0")])
        case "shell,v2,raw:fail": answer([packet(1, "out") + packet(2, "it broke\n") + packet(3, "\u{1}")])
        case "shell:echo": answer([Data("old\r\nshell\r\n".utf8)])
        case "exec:big": answer((0..<50).map { Data(repeating: $0, count: 4000) })
        case "exec:stuck", "sync:", "shell,v2,raw:": reply(.okay, id + 100, id)
        default: reply(.close, 0, id)
        }
    }

    private func written(_ message: AdbMessage) {
        let id = message.arg0
        if services[id] == "shell,v2,raw:" { typed = received[id] ?? Data() }
        if services[id] == "sync:", let all = received[id] {
            synced = all
            if all.count >= 8, all.suffix(8).prefix(4) == Data("DONE".utf8) {
                let bad = all.range(of: Data("/forbidden".utf8)) != nil
                reply(.write, id + 100, id, bad ? Data("FAIL".utf8) + [9, 0, 0, 0] + Data("read-only".utf8)
                      : Data("OKAY".utf8) + [0, 0, 0, 0])
            }
        }
    }
}

final class AdbTests: XCTestCase {
    private func connected(_ daemon: FakeDaemon) async throws -> AdbConnection {
        let connection = AdbConnection(stream: daemon)
        try await connection.connect(signer: FakeSigner(), timeout: 2, approvalTimeout: 2)
        return connection
    }

    func testPublicKeyMatchesAdb() throws {
        let encoded = try AdbPublicKey.encode(pkcs1: Data(base64Encoded: samplePKCS1)!, name: "remio@iphone")
        XCTAssertEqual(String(decoding: encoded, as: UTF8.self), sampleAndroid + " remio@iphone\0")
        XCTAssertThrowsError(try AdbPublicKey.encode(pkcs1: Data([0x30, 3, 2]), name: ""))
    }

    func testMessages() throws {
        let message = AdbMessage(command: .open, arg0: 1, arg1: 2, payload: Data("shell:\0".utf8))
        var buffer = message.encoded + message.encoded.prefix(30)
        XCTAssertEqual(buffer.prefix(4), Data("OPEN".utf8))
        XCTAssertEqual(try AdbMessage.take(from: &buffer), message)
        XCTAssertNil(try AdbMessage.take(from: &buffer))
        XCTAssertEqual(buffer.count, 30)
        var web = Data("HTTP/1.1 400 Bad Request\r\n\r\n".utf8)
        XCTAssertThrowsError(try AdbMessage.take(from: &web))
    }

    func testKnownPhone() async throws {
        let daemon = FakeDaemon(.known)
        let connection = try await connected(daemon)
        let model = await connection.model
        XCTAssertEqual(model, "Pretend TV")
        XCTAssertEqual(daemon.signature, Data("signed:".utf8) + Data(repeating: 7, count: 20))
    }

    func testNewPhoneAsksOnce() async throws {
        let asked = expectation(description: "asked")
        let connection = AdbConnection(stream: FakeDaemon(.asks))
        try await connection.connect(signer: FakeSigner(), timeout: 2) { asked.fulfill() }
        await fulfillment(of: [asked], timeout: 1)
    }

    func testProblemsWhileConnecting() async {
        for (door, reason) in [(FakeDaemon.Door.refuses, "did not allow"), (.tls, "pairing code"), (.silent, "did not answer")] {
            await expectError(reason) {
                try await AdbConnection(stream: FakeDaemon(door)).connect(signer: FakeSigner(), timeout: 0.2)
            }
        }
    }

    func testShell() async throws {
        let connection = try await connected(FakeDaemon())
        let text = try await connection.shell("echo")
        XCTAssertEqual(text, "hello")
        await expectError("it broke") { _ = try await connection.shell("fail") }
        await expectError("refused") { _ = try await connection.output(of: "nothing:", timeout: 1) }
    }

    func testOlderShell() async throws {
        let daemon = FakeDaemon()
        daemon.features = "cmd"
        let text = try await connected(daemon).shell("echo")
        XCTAssertEqual(text, "old\nshell")
    }

    func testManyCommandsAtOnce() async throws {
        let connection = try await connected(FakeDaemon())
        try await withThrowingTaskGroup(of: Int.self) { group in
            for _ in 0..<20 { group.addTask { try await connection.output(of: "exec:big", timeout: 5).count } }
            for try await size in group { XCTAssertEqual(size, 200_000) }
        }
    }

    func testOneSlowCommandDoesNotEndTheConnection() async throws {
        let connection = try await connected(FakeDaemon())
        await expectError("did not answer in time") { _ = try await connection.output(of: "exec:stuck", timeout: 0.2) }
        let text = try await connection.shell("echo")
        XCTAssertEqual(text, "hello")
    }

    func testLosingTheTv() async throws {
        let daemon = FakeDaemon()
        let connection = try await connected(daemon)
        async let stuck = connection.output(of: "exec:stuck", timeout: 5)
        try await Task.sleep(nanoseconds: 100_000_000)
        daemon.close()
        do { _ = try await stuck; XCTFail("It should have failed.") } catch { XCTAssertEqual(error.localizedDescription, "The TV disconnected.") }
        let open = await connection.isOpen
        XCTAssertFalse(open)
        await expectError("disconnected") { _ = try await connection.shell("echo") }
    }

    func testPush() async throws {
        let daemon = FakeDaemon()
        let connection = try await connected(daemon)
        let file = Data((0..<150_000).map { UInt8(truncatingIfNeeded: $0) })
        try await connection.push(file, to: "/data/a.jar")
        var expected = Data("SEND".utf8) + [17, 0, 0, 0] + Data("/data/a.jar,33188".utf8)
        for start in stride(from: 0, to: file.count, by: 65536) {
            let part = file[start..<min(start + 65536, file.count)]
            expected += Data("DATA".utf8)
            expected.append(littleEndian: UInt32(part.count))
            expected += part
        }
        XCTAssertEqual(daemon.synced.prefix(expected.count), expected)
        XCTAssertLessThanOrEqual(daemon.largest, 4096)
        XCTAssertEqual(daemon.faults, [])
        await expectError("read-only") { try await connection.push(file, to: "/forbidden") }
    }

    func testKeysStayInOrder() async throws {
        let daemon = FakeDaemon()
        let connection = try await connected(daemon)
        for number in 0..<30 { try await connection.typeInShell("key \(number)") }
        try await Task.sleep(nanoseconds: 100_000_000)
        let lines = String(decoding: daemon.typed, as: UTF8.self).allMatches("key \\d+").map { $0[0] }
        XCTAssertEqual(lines, (0..<30).map { "key \($0)" })
    }
}
