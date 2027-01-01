#if canImport(Security)
import Foundation
import Security

/// This phone's own key. It is made once, and never leaves the Keychain of this phone.
public struct PhoneKey: AdbSigner, @unchecked Sendable {
    private let key: SecKey
    public let publicKey: Data

    /// `permanent: false` is for tests, which have no Keychain.
    public init(permanent: Bool = true) throws {
        let tag = Data("remio.adb.key".utf8)
        let query: [CFString: Any] = [kSecClass: kSecClassKey, kSecAttrApplicationTag: tag,
                                      kSecAttrKeyType: kSecAttrKeyTypeRSA, kSecReturnRef: true]
        var item: CFTypeRef?
        let status = permanent ? SecItemCopyMatching(query as CFDictionary, &item) : errSecItemNotFound
        if status == errSecSuccess, let item {
            key = item as! SecKey
        } else if status == errSecItemNotFound {
            var attributes: [CFString: Any] = [kSecAttrKeyType: kSecAttrKeyTypeRSA, kSecAttrKeySizeInBits: 2048]
            if permanent {
                attributes[kSecPrivateKeyAttrs] = [
                    kSecAttrIsPermanent: true, kSecAttrApplicationTag: tag,
                    kSecAttrAccessible: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly] as [CFString: Any]
            }
            var error: Unmanaged<CFError>?
            guard let made = SecKeyCreateRandomKey(attributes as CFDictionary, &error) else {
                throw TvError("This phone could not make its key: \(Self.text(error))")
            }
            key = made
        } else {
            // A new key would make the TV ask again, so don't replace one that only can't be read now.
            throw TvError("This phone's key can't be read now (\(status)). Unlock the phone and try again.")
        }
        guard let open = SecKeyCopyPublicKey(key), let der = SecKeyCopyExternalRepresentation(open, nil) else {
            throw TvError("This phone's key could not be read.")
        }
        publicKey = try AdbPublicKey.encode(pkcs1: der as Data, name: "remio@iphone")
    }

    public func sign(_ token: Data) throws -> Data {
        var error: Unmanaged<CFError>?
        guard token.count == 20, let signature = SecKeyCreateSignature(
            key, .rsaSignatureDigestPKCS1v15SHA1, token as CFData, &error) else {
            throw TvError("This phone could not answer the TV: \(Self.text(error))")
        }
        return signature as Data
    }

    private static func text(_ error: Unmanaged<CFError>?) -> String {
        error.map { ($0.takeRetainedValue() as Error).localizedDescription } ?? "unknown problem"
    }
}
#endif
