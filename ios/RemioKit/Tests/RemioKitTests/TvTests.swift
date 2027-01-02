import XCTest
@testable import RemioKit

func expectError(_ part: String, file: StaticString = #filePath, line: UInt = #line,
                 _ work: () async throws -> Void) async {
    do {
        try await work()
        XCTFail("This should have failed: \(part)", file: file, line: line)
    } catch {
        XCTAssertTrue(error.localizedDescription.contains(part), error.localizedDescription, file: file, line: line)
    }
}

final class TvTests: XCTestCase {
    let pretend = PretendTv()
    lazy var tv = Tv(link: pretend, helper: MediaHelper(jar: Data("jar".utf8), version: "abc"))

    func testStatus() async throws {
        pretend.app = Catalog.just
        pretend.state = "PLAYING"
        let status = try await tv.status()
        XCTAssertTrue(status.awake)
        XCTAssertEqual(status.app, Catalog.just)
        XCTAssertEqual([status.volume, status.volumeMax, status.timer], [12, 60, 90])
        XCTAssertFalse(status.muted)
        XCTAssertEqual(status.sessions, [Catalog.just: "PLAYING", Catalog.vlc: "STOPPED"])
        // It was read 10 seconds after the player last said where it was.
        XCTAssertEqual(status.media, .init(package: Catalog.just, state: "PLAYING", position: 80, id: "A film Someone",
                                           title: "A film", subtitle: "Someone"))
    }

    func testStatusWithoutAnswers() {
        XCTAssertEqual(TvStatus(parsing: ""), TvStatus(parsing: "nonsense"))
        XCTAssertNil(TvStatus(parsing: "").media)
        XCTAssertNil(TvStatus(parsing: "@@timer\n@@media\n").timer)
    }

    func testStatusOfAnOlderAndroid() {
        let status = TvStatus(parsing: """
        @@media
              ownerPid=5
              package=org.example
              active=true
              state=PlaybackState {state=2, position=61000, buffered position=0, speed=0.0, updated=5, actions=1
              metadata: size=1, description=http://a/b.mp4?x=1, null
        """)
        XCTAssertEqual(status.media?.state, "PAUSED")
        XCTAssertEqual(status.media?.position, 61)
        XCTAssertEqual(status.media?.title, "")  // A link is not a title.
    }

    func testKeys() async throws {
        try await tv.key(.down, times: 3)
        try await tv.key(.digit(4))
        XCTAssertEqual(pretend.commands, ["KEYS input keyevent 20 20 20", "KEYS input keyevent 11"])
        XCTAssertEqual(Key.digit(9), .num9)
    }

    func testHideAndShow() async throws {
        let hidden = try await tv.apps(hidden: true)
        XCTAssertEqual(Array(hidden.keys), ["com.example.off"])  // The one without an icon is left out.
        try await tv.hide("to.sflix.app")
        let left = try await tv.apps()
        XCTAssertNil(left["to.sflix.app"])
        await expectError("Sflix is hidden on this TV") { try await self.tv.launch("to.sflix.app") }
        try await tv.show("to.sflix.app")
        try await tv.launch("to.sflix.app")
        XCTAssertEqual(pretend.commands.last, "am start -n to.sflix.app/.Main 2>&1 || true")
        await expectError("not installed") { try await self.tv.launch("com.nothing") }
    }

    func testNeededAppsCannotBeHidden() async {
        for package in Catalog.keepShown.union([PretendTv.home]) {
            await expectError("can't be hidden") { try await self.tv.hide(package) }
        }
        XCTAssertFalse(pretend.commands.contains { $0.contains("disable-user") })
        pretend.refusal = "Error: java.lang.SecurityException: no"
        await expectError("did not hide Sflix: Error: java.lang.SecurityException") { try await self.tv.hide("to.sflix.app") }
    }

    func testVLC() async throws {
        try await tv.play(link: " http://a/it's.mp4?x=1&y=2 ", with: .vlc)
        XCTAssertEqual(pretend.commands.last, "am force-stop org.videolan.vlc; sleep 1; am start -W -a "
                       + "android.intent.action.VIEW -d 'http://a/it'\"'\"'s.mp4?x=1&y=2' -t 'video/*' "
                       + "-p org.videolan.vlc --ez from_start true 2>&1 || true")
        await expectError("full link") { try await self.tv.play(link: "movie.mp4", with: .vlc) }
        pretend.vlcReply = "Error: Activity not started, unable to resolve Intent { x }"
        await expectError("VLC is not installed") { try await self.tv.play(link: "http://a/b", with: .vlc) }
        pretend.vlcReply = "Status: timeout"
        await expectError("did not open") { try await self.tv.play(link: "http://a/b", with: .vlc) }
    }

    func testJustPlayer() async throws {
        for (state, leaves) in [("PLAYING", true), ("PAUSED", true), ("STOPPED", false), ("", false)] {
            pretend.state = state
            try await tv.play(link: "http://a/b.mp4", with: .just)
            XCTAssertEqual(pretend.commands.last?.hasPrefix("input keyevent 3; sleep 1; "), leaves, state)
        }
        await expectError("WMV") { try await self.tv.play(link: "http://a/b.WMV?x=1", with: .just) }
        let careful = Tv(link: pretend, helper: nil, trustsHTTPS: { _ in false })
        await expectError("certificate") { try await careful.play(link: "https://a/b.mp4", with: .just) }
        pretend.off.insert(Catalog.just)
        await expectError("Just Player is hidden") { try await self.tv.play(link: "http://a/b.mp4", with: .just) }
    }

    func testLinks() async throws {
        try await tv.open(link: "youtu.be/abc")
        XCTAssertEqual(pretend.commands.last, "am start -a android.intent.action.VIEW -d https://youtu.be/abc "
                       + "-p com.google.android.youtube.tv 2>&1 || true")
        try await tv.open(link: "https://notyoutube.com/a b")
        XCTAssertEqual(pretend.commands.last, "am start -a android.intent.action.VIEW -d 'https://notyoutube.com/a b' 2>&1 || true")
        try await tv.searchYouTube("فيلم & a+b")
        XCTAssertTrue(pretend.commands.last!.contains("search_query=%D9%81%D9%8A%D9%84%D9%85+%26+a%2Bb"))
    }

    func testMirroringAnIPhone() async throws {
        // Without a receiver, the TV only shows where to get one.
        let missing = try await tv.openReceiver()
        XCTAssertEqual(missing, .inStore)
        XCTAssertTrue(pretend.commands.last!.contains("details?id=io.github.jqssun.airplay"), pretend.commands.last!)
        XCTAssertTrue(pretend.commands.last!.contains("-p com.android.vending"))
        XCTAssertFalse(pretend.commands.contains { $0.contains("install") })

        pretend.added = [Catalog.airPlayReceiver: ".MainActivity"]
        let installed = try await tv.openReceiver()
        XCTAssertEqual(installed, .opened(Catalog.airPlayReceiver))

        // The TV's own one wins.
        pretend.added["com.realtek.airplay2"] = "com.realtek.media.airplay2.MainActivity"
        let own = try await tv.openReceiver()
        XCTAssertEqual(own, .opened("com.realtek.airplay2"))
        XCTAssertEqual(pretend.commands.suffix(2), [
            "input keyevent 224", "am start -n com.realtek.airplay2/com.realtek.media.airplay2.MainActivity 2>&1 || true"])

        pretend.added = ["com.realtek.airplay2": ".Main"]
        pretend.off.insert("com.realtek.airplay2")
        await expectError("AirPlay is hidden on this TV") { _ = try await self.tv.openReceiver() }
    }

    func testTyping() async throws {
        try await tv.type("50%s it's", enter: true)
        XCTAssertEqual(pretend.commands, ["input text 50%", "input text 's it'\"'\"'s'", "input keyevent 66"])
        await expectError("English letters") { try await self.tv.type("مرحبا") }
    }

    func testSeekingCopiesTheHelperOnce() async throws {
        pretend.helperReplies = ["missing", "org.a\t3\t61500\t120000\t1\tQSBmaWxt"]
        let progress = try await tv.progress()
        XCTAssertEqual(progress, Progress(package: "org.a", playing: true, position: 61.5, duration: 120, canSeek: true, title: "A film"))
        XCTAssertEqual(pretend.files["/data/local/tmp/joodmedia-abc.jar"], Data("jar".utf8))
        pretend.helperReplies = ["nothing", "error\tThis video or app does not allow seeking."]
        await expectError("Nothing is playing") { try await self.tv.seek(to: 5) }
        XCTAssertTrue(pretend.commands.last!.contains("JoodMedia seek 5000 "))
        await expectError("does not allow seeking") { try await self.tv.seek(to: 5) }
    }

    func testSleepTimerAndScenes() async throws {
        try await tv.run(TvScene(name: "Bedtime", volume: 8, sleep: 45))
        XCTAssertEqual(pretend.commands.first, "cmd media_session volume --show --stream 3 --set 8")
        XCTAssertTrue(pretend.commands.last!.contains("sleep 2700; rm -f /data/local/tmp/joodtv_sleep; input keyevent 223"))
        try await tv.run(TvScene(name: "Off", off: true))
        XCTAssertEqual(pretend.commands.suffix(2), ["cmd media_session dispatch pause", "KEYS input keyevent 223"])
        await expectError("at least one minute") { try await self.tv.sleep(in: 0) }
    }

    func testScreenshotSkipsWarnings() async throws {
        pretend.files["exec:screencap -p"] = Data("warning\n".utf8) + [0x89, 0x50, 0x4e, 0x47, 1, 2]
        let picture = try await tv.screenshot()
        XCTAssertEqual(picture, Data([0x89, 0x50, 0x4e, 0x47, 1, 2]))
    }

    func testTimes() throws {
        XCTAssertEqual([clock(5), clock(750), clock(3725), clock(-3)], ["0:05", "12:30", "1:02:05", "0:00"])
        XCTAssertEqual(try TimeInput("1:02:05"), .to(3725))
        XCTAssertEqual(try TimeInput(" 12:30 "), .to(750))
        XCTAssertEqual(try TimeInput("-1:00"), .jump(-60))
        XCTAssertEqual(try TimeInput("+30"), .jump(30))
        XCTAssertEqual(try TimeInput("50%"), .percent(50))
        for wrong in ["", "abc", "1:75", "101%", "1:2:3:4", "99999999999999999999"] {
            XCTAssertThrowsError(try TimeInput(wrong), wrong)
        }
    }

    func testNames() {
        XCTAssertEqual(Catalog.name(of: "to.sflix.app"), "Sflix")
        XCTAssertEqual(Catalog.name(of: "com.netflix.ninja"), "Netflix")
        XCTAssertEqual(Catalog.name(of: "com.tv"), "com.tv")
    }

    func testScenesUseTheDesktopFormat() throws {
        let scene = try JSONDecoder().decode(TvScene.self, from: Data(#"{"name": "Movie", "wake": true, "volume": 25}"#.utf8))
        XCTAssertEqual([scene.name, "\(scene.volume ?? 0)"], ["Movie", "25"])
        XCTAssertNil(scene.sleep)
    }
}
