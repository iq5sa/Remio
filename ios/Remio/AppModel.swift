import CryptoKit
import RemioKit
import SwiftUI

/// What the screens show, and everything they can ask for. TV commands live in RemioKit.
@MainActor
final class AppModel: ObservableObject {
    enum Link: Equatable { case offline, connecting(String), waitingForApproval, online }

    struct Note: Equatable {
        var text: String
        var isError = false
        var id = UUID()
    }

    @Published var settings = Settings.load() { didSet { if settings != oldValue { settings.save() } } }
    @Published private(set) var link = Link.offline
    @Published private(set) var status: TvStatus?
    @Published private(set) var apps: [String: String] = [:]
    @Published private(set) var hiddenApps: [String: String] = [:]
    @Published private(set) var length = 0  // Seconds of the current video, 0 while unknown
    @Published private(set) var note: Note?
    @Published private(set) var isSearching = false
    @Published private(set) var foundTvs: [String] = []
    @Published var volume: Double = 0

    private var statusTime = Date()
    private var connection: AdbConnection?
    private var pending: AdbConnection?  // Still connecting, perhaps waiting for an answer on the TV.
    private var tv: Tv?
    private var connecting: Task<Void, Never>?
    private var polling: Task<Void, Never>?
    private var isReading = false
    private var active = false
    private var nextTry = Date.distantPast
    private var toldProblem = false  // Retries stay quiet after the first one.
    private var volumeHold = Date.distantPast  // Don't let an older answer move the slider back.
    private var volumePush: Task<Void, Never>?
    private var lengthOf = ""
    private var lengthTries = 0
    private var seekTarget: Int?
    private var seekHold = Date.distantPast
    private var seekPush: Task<Void, Never>?
    private var noteTimer: Task<Void, Never>?
    private var castWait: Task<Void, Never>?
    private var castSecret = ""  // The broadcast that the TV was last told about
    private let keys: AsyncStream<(Key, Int)>.Continuation

    private static let helper: MediaHelper? = {
        guard let file = Bundle.main.url(forResource: "joodmedia", withExtension: "jar"),
              let jar = try? Data(contentsOf: file) else { return nil }
        let sum = SHA256.hash(data: jar).map { String(format: "%02x", $0) }.joined()
        return MediaHelper(jar: jar, version: String(sum.prefix(10)))
    }()

    init() {
        let (stream, keys) = AsyncStream<(Key, Int)>.makeStream()
        self.keys = keys
        Task { [weak self] in  // One after the other, so that they arrive in order.
            for await (key, times) in stream { await self?.send(key, times) }
        }
    }

    var isOnline: Bool { link == .online }

    var heading: String {
        switch link {
        case .online: return settings.devices.first { $0.address == settings.lastDevice }?.name ?? settings.lastDevice
        case .connecting: return "Connecting…"
        case .waitingForApproval: return "Accept the request on the TV"
        case .offline: return "Not connected"
        }
    }

    // MARK: Messages

    func say(_ text: String, isError: Bool = false) {
        note = Note(text: text, isError: isError)
        UIAccessibility.post(notification: .announcement, argument: text)
        noteTimer?.cancel()
        noteTimer = Task {
            try? await Task.sleep(nanoseconds: isError ? 7_000_000_000 : 2_500_000_000)
            if !Task.isCancelled { note = nil }
        }
    }

    func dismissNote() { note = nil }

    // MARK: Connecting

    func phaseChanged(active: Bool, background: Bool) {
        self.active = active
        if active {
            nextTry = .distantPast
            toldProblem = false
            guard polling == nil else { return }
            polling = Task { [weak self] in
                while !Task.isCancelled {
                    await self?.poll()
                    try? await Task.sleep(nanoseconds: 4_000_000_000)
                }
            }
        } else if background {
            // iOS ends the connection soon after this anyway.
            polling?.cancel()
            polling = nil
            if connecting == nil { disconnect() }
        }
    }

    /// Connects to a TV the user chose, as "192.168.1.50" or "192.168.1.50:5555".
    func connect(to address: String) {
        guard let (host, port) = Self.parse(address) else {
            return say("Enter the TV's IP address, for example 192.168.1.50.", isError: true)
        }
        disconnect()
        start(host: host, port: port, quietly: false)
    }

    static func parse(_ address: String) -> (host: String, port: UInt16)? {
        let parts = address.trimmingCharacters(in: .whitespacesAndNewlines).split(separator: ":", omittingEmptySubsequences: false)
        guard let host = parts.first, !host.isEmpty, !host.contains(where: { $0.isWhitespace || $0 == "/" }),
              parts.count <= 2 else { return nil }
        guard parts.count == 2 else { return (String(host), 5555) }
        return UInt16(parts[1]).flatMap { $0 == 0 ? nil : (String(host), $0) }
    }

    private func start(host: String, port: UInt16, quietly: Bool) {
        let address = "\(host):\(port)"
        link = .connecting(address)
        let made = AdbConnection(stream: NetworkStream(host: host, port: port))
        pending = made
        connecting = Task {
            do {
                try await made.connect(signer: try PhoneKey()) { [weak self] in
                    Task { @MainActor in if case .connecting = self?.link { self?.link = .waitingForApproval } }
                }
                let model = await made.model
                if Task.isCancelled { return await made.close() }
                connected(made, address: address, model: model)
            } catch {
                if Task.isCancelled { return }
                (connecting, pending) = (nil, nil)
                link = .offline
                // A failed try of another TV must not bring back the last one while the user is still choosing.
                nextTry = quietly || address == settings.lastDevice ? Date().addingTimeInterval(12) : .distantFuture
                if !quietly || !toldProblem { say(error.localizedDescription, isError: true) }
                toldProblem = true
            }
        }
    }

    private func connected(_ made: AdbConnection, address: String, model: String) {
        (connecting, pending) = (nil, nil)
        connection = made
        if let index = settings.devices.firstIndex(where: { $0.address == address }) {
            if settings.devices[index].name == address, !model.isEmpty { settings.devices[index].name = model }
        } else {
            settings.devices.append(SavedTv(name: model.isEmpty ? address : model, address: address))
        }
        settings.lastDevice = address
        let names = settings
        tv = Tv(link: made, helper: Self.helper, appName: { names.appName($0) },
                trustsHTTPS: { await LocalNetwork.trustsCertificate(of: $0) })
        link = .online
        toldProblem = false
        note = nil
        Task { await poll() }
        loadApps()
    }

    #if DEBUG
    /// A pretend TV, to look at the screens without one. See Demo.swift.
    func showDemo() {
        active = true
        tv = Tv(link: DemoLink(), helper: Self.helper)
        settings.devices = [SavedTv(name: "Living room TV", address: "192.168.1.50:5555")]
        settings.lastDevice = "192.168.1.50:5555"
        link = .online
        Task { await poll() }
        loadApps()
    }
    #endif

    func disconnect() {
        connecting?.cancel()
        for old in [connection, pending].compactMap({ $0 }) { Task { await old.close() } }
        (connecting, pending) = (nil, nil)
        (connection, tv, status, link) = (nil, nil, nil, .offline)
        (apps, hiddenApps) = ([:], [:])
        (length, lengthOf, seekTarget) = (0, "", nil)
    }

    func forget(_ device: SavedTv) {
        if settings.lastDevice == device.address {
            disconnect()
            settings.lastDevice = ""
        }
        settings.devices.removeAll { $0 == device }
    }

    func rename(_ device: SavedTv, to name: String) {
        let name = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty, let index = settings.devices.firstIndex(of: device) else { return }
        settings.devices[index].name = name
    }

    func findTvs() {
        guard !isSearching else { return }
        isSearching = true
        foundTvs = []
        Task {
            do {
                foundTvs = try await LocalNetwork.findTvs()
                if foundTvs.isEmpty {
                    say("No TV was found. Check that debugging is on, and that Remio may use the local network "
                        + "in Settings > Privacy & Security.", isError: true)
                }
            } catch {
                say(error.localizedDescription, isError: true)
            }
            isSearching = false
        }
    }

    // MARK: Reading the TV

    private func poll() async {
        guard active else { return }
        guard let tv else {
            if connecting == nil, Date() > nextTry, let (host, port) = Self.parse(settings.lastDevice) {
                start(host: host, port: port, quietly: true)
            }
            return
        }
        guard !isReading else { return }
        isReading = true
        defer { isReading = false }
        let asked = connection
        do {
            let new = try await tv.status()
            if asked === connection { show(new) }
        } catch {
            guard asked === connection else { return }
            disconnect()
            nextTry = .distantPast
            say("Lost the TV, reconnecting…", isError: true)
        }
    }

    private func pollSoon(_ seconds: Double = 0.8) {
        Task {
            try? await Task.sleep(nanoseconds: UInt64(seconds * 1e9))
            await poll()
        }
    }

    private func show(_ new: TvStatus) {
        var new = new
        if let target = seekTarget, Date() < seekHold {
            new.media?.position = target  // The TV is still on its way there.
        } else {
            seekTarget = nil
        }
        (status, statusTime) = (new, Date())
        if let level = new.volume, Date() > volumeHold { volume = Double(level) }
        findLength(new.media)
    }

    /// Asks for the video's length once per video; players need a moment to know it.
    private func findLength(_ media: TvStatus.Media?) {
        let video = media.map { $0.package + "\n" + $0.id } ?? ""
        if video != lengthOf { (lengthOf, length, lengthTries) = (video, 0, 0) }
        guard let tv, let media, length == 0, lengthTries < 5 else { return }
        lengthTries += 1
        Task {
            // Without a length, the bar just stays away.
            guard let found = try? await tv.progress(), lengthOf == video, found.package == media.package else { return }
            if found.canSeek { length = Int(found.duration) } else { lengthTries = 5 }
        }
    }

    func position(at date: Date = Date()) -> Int {
        guard let media = status?.media else { return 0 }
        let now = media.position + (media.isPlaying ? Int(max(0, date.timeIntervalSince(statusTime))) : 0)
        return length > 0 ? min(now, length) : now
    }

    /// Seconds until the sleep timer ends, or nil when it is off.
    func timerLeft(at date: Date = Date()) -> Int? {
        guard let timer = status?.timer else { return nil }
        let left = timer - Int(date.timeIntervalSince(statusTime))
        return left > 0 ? left : nil
    }

    // MARK: Doing things

    /// Does something on the TV and tells how it went.
    func act(_ message: String = "", busy: String = "", _ job: @escaping @MainActor (Tv) async throws -> Void) {
        guard let tv else { return say("No TV is connected yet.", isError: true) }
        if !busy.isEmpty { say(busy) }
        Task {
            do {
                try await job(tv)
                if !message.isEmpty { say(message) }
            } catch {
                say(error.localizedDescription, isError: true)
            }
            pollSoon()
        }
    }

    // MARK: Showing this iPhone's screen

    /// Why the TV can't show the screen now, or nil.
    var mirrorProblem: String? {
        if !isOnline { return "No TV is connected yet." }
        // While the list is still empty, the TV gives the answer itself.
        if !apps.isEmpty, apps[Catalog.vlc] == nil {
            return hiddenApps[Catalog.vlc] == nil ? "Mirroring needs VLC on the TV. Install it from the TV's Play Store, then try again."
                : "VLC is hidden on this TV. Show it first, in Apps."
        }
        return nil
    }

    /// The user opened iOS's broadcast question. Once the broadcast runs, the TV opens it.
    func awaitBroadcast() {
        castWait?.cancel()
        castWait = Task { [weak self] in
            for _ in 0..<120 {
                try? await Task.sleep(nanoseconds: 500_000_000)
                if Task.isCancelled { return }
                guard let secret = await Cast.secret() else { continue }
                // The same one means that the question was about stopping it.
                if secret == self?.castSecret { continue }
                self?.showBroadcast(secret)
                return
            }
        }
    }

    private func showBroadcast(_ secret: String) {
        guard let address = LocalNetwork.wifiAddress() else {
            return say("Connect this iPhone to the same Wi-Fi as the TV first.", isError: true)
        }
        act("The TV shows this iPhone", busy: "Opening it on the TV…") { [weak self] tv in
            try await tv.key(.wake)
            try await tv.play(link: Cast.link(secret: secret, host: address), with: .vlc)
            self?.castSecret = secret
        }
    }

    func press(_ key: Key, times: Int = 1) {
        guard isOnline else { return say("No TV is connected yet.", isError: true) }
        keys.yield((key, times))
    }

    private func send(_ key: Key, _ times: Int) async {
        guard let tv else { return }
        do {
            try await tv.key(key, times: times)
        } catch {
            say(error.localizedDescription, isError: true)
        }
        switch key {
        case .home, .wake, .sleep, .mute, .volumeUp, .volumeDown: pollSoon()
        default: break
        }
    }

    func togglePower() {
        guard isOnline else { return press(.power) }
        let asleep = status?.awake == false
        press(asleep ? .wake : .sleep)
        say(asleep ? "Waking the TV" : "Turning the TV off")
    }

    func volumeMoved() {
        let level = Int(volume)
        volumeHold = Date().addingTimeInterval(2.5)
        volumePush?.cancel()
        volumePush = Task {
            try? await Task.sleep(nanoseconds: 180_000_000)
            if !Task.isCancelled { act { try await $0.setVolume(level) } }
        }
    }

    // MARK: Seeking

    /// Shows the new time at once, then tells the TV; quick presses become one jump.
    func seek(to seconds: Int) {
        guard let tv, status?.media != nil, length > 0 else { return }
        let target = max(0, min(seconds, length))
        status?.media?.position = target
        (seekTarget, seekHold, statusTime) = (target, Date().addingTimeInterval(4), Date())
        seekPush?.cancel()
        seekPush = Task {
            try? await Task.sleep(nanoseconds: 350_000_000)
            if Task.isCancelled { return }
            do {
                try await tv.seek(to: target)
                if seekTarget == target { seekHold = Date().addingTimeInterval(1.5) }
            } catch {
                seekTarget = nil
                say(error.localizedDescription, isError: true)
            }
            pollSoon(1.7)
        }
    }

    func jump(_ seconds: Int) { seek(to: position() + seconds) }

    func seek(text: String) {
        do {
            switch try TimeInput(text) {
            case .to(let seconds): seek(to: seconds)
            case .jump(let seconds): jump(seconds)
            case .percent(let share): seek(to: length * share / 100)
            }
        } catch {
            say(error.localizedDescription, isError: true)
        }
    }

    // MARK: Apps

    func loadApps() {
        act { [weak self] tv in
            let shown = try await tv.apps(), hidden = try await tv.apps(hidden: true)
            self?.apps = shown
            self?.hiddenApps = hidden
        }
    }

    /// The chosen ones, or the well-known apps this TV has until you choose.
    var favorites: [String] { (settings.favorites ?? Catalog.suggested).filter { apps[$0] != nil } }

    func toggleFavorite(_ package: String) {
        // Keep favorites that this TV doesn't have, because they may belong to another one.
        var chosen = settings.favorites ?? favorites
        if let index = chosen.firstIndex(of: package) { chosen.remove(at: index) } else { chosen.append(package) }
        settings.favorites = chosen
    }

    func launch(_ package: String) { act("Opened \(settings.appName(package))") { try await $0.launch(package) } }
    func close(_ package: String) { act("Closed \(settings.appName(package))") { try await $0.close(package) } }

    func setHidden(_ package: String, _ hidden: Bool) {
        act("\(settings.appName(package)) is \(hidden ? "hidden" : "shown again")") { [weak self] tv in
            if hidden { try await tv.hide(package) } else { try await tv.show(package) }
            self?.loadApps()
        }
    }

    func renameApp(_ package: String, to name: String) {
        let name = name.trimmingCharacters(in: .whitespacesAndNewlines)
        settings.appNames[package] = name.isEmpty ? nil : name
    }
}
