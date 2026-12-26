// swift-tools-version:5.10
// Swift paketi tanımı: derleyiciye bu klasörde tek bir komut satırı programı olduğunu söyler.
import PackageDescription

let package = Package(
    name: "parca-tarama",
    platforms: [.macOS(.v14)],  // ilerleme süresi ve pozlar macOS 14+ gerektirir
    targets: [
        .executableTarget(
            name: "parca-tarama",
            path: "Sources/parca-tarama"
        )
    ]
)
