// swift-tools-version:5.9
import PackageDescription

// Everything that talks to the TV. It has no screens, so most of it can be tested on Linux too.
let package = Package(
    name: "RemioKit",
    platforms: [.iOS(.v16), .macOS(.v13)],
    products: [.library(name: "RemioKit", targets: ["RemioKit"])],
    targets: [
        .target(name: "RemioKit"),
        .testTarget(name: "RemioKitTests", dependencies: ["RemioKit"]),
    ]
)
