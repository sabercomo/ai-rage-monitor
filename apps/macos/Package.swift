// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "RageMonitor",
    platforms: [.macOS(.v13)],
    products: [
        .executable(name: "RageMonitor", targets: ["RageMonitor"])
    ],
    targets: [
        .executableTarget(name: "RageMonitor", path: "Sources/RageMonitor")
    ]
)
