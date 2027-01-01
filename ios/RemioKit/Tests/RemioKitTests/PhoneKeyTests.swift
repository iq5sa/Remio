#if canImport(Security)
import XCTest
@testable import RemioKit

final class PhoneKeyTests: XCTestCase {
    func testKeyAndSignature() throws {
        let key = try PhoneKey(permanent: false)
        let text = String(decoding: key.publicKey.dropLast(), as: UTF8.self)
        XCTAssertTrue(text.hasSuffix(" remio@iphone"))
        XCTAssertEqual(Data(base64Encoded: text.components(separatedBy: " ")[0])?.count, 524)
        XCTAssertEqual(try key.sign(Data(repeating: 1, count: 20)).count, 256)
        XCTAssertThrowsError(try key.sign(Data()))
    }
}
#endif
