import AppKit
import XCTest
@testable import LoomCompiler
@testable import LoomCore
@testable import LoomCoreAnimationCA
@testable import LoomUI

final class RowCaptureCostsTests: XCTestCase {
    private func storage(_ motion: LoomRowMotion, rows: Int, frames: Int, images: Int) throws -> (Int, Int) {
        let host = Mirror(reflecting: motion)
        let values = Mirror(reflecting: host.descendant("batch") ?? motion)
        let captures = try XCTUnwrap(values.descendant("captured") as? [AnyHashable: LoomRowCapture])
        XCTAssertEqual(captures.count, rows)
        XCTAssertEqual(captures.values.reduce(0) { $0 + $1.drawnFrames.count }, frames)
        if let pictures = values.descendant("images") as? [AnyHashable: CGImage] {
            XCTAssertEqual(pictures.count, images)
            return (captures.capacity, pictures.capacity)
        }
        typealias Ghost = (image: CGImage, frame: CGRect)
        let pictures = try XCTUnwrap(values.descendant("ghosts") as? [AnyHashable: Ghost])
        XCTAssertEqual(pictures.count, images)
        return (captures.capacity, pictures.capacity)
    }

    func testCaptureCostsForFixedLayerSets() throws {
        let document = try LoomCompiler.compile("Spacer()")
        let view = LoomView(document: document, context: LoomUIContext(theme: .light, localize: { $0 }),
                            frame: NSRect(x: 0, y: 0, width: 128, height: 384), trust: .app)
        view.structuralAnimation = 0
        view.updateNow()
        let root = try XCTUnwrap(view.layer)
        let hosted = NSView(frame: .zero)
        for kind in ["hosted", "primary", "parts"] {
            let motion = LoomRowMotion(policy: .init(document: nil))
            motion.scheduleRestore = { _, work in work() }
            var rows: [AnyHashable: LoomRowMotion.Target] = [:]
            for index in 0 ..< 32 {
                let frame = CGRect(x: 0, y: CGFloat(index * 12), width: 128, height: 12)
                let count = kind == "parts" ? 4 : 1
                var layers: [CALayer] = []
                for part in 0 ..< count {
                    let layer = CALayer()
                    layer.frame = CGRect(x: CGFloat(part * 32), y: frame.minY, width: 32, height: 12)
                    layer.backgroundColor = NSColor.blue.cgColor
                    root.addSublayer(layer)
                    layers.append(layer)
                }
                rows[index] = LoomRowMotion.Target(layers: layers, frame: frame, isLayerless: kind == "parts",
                                                   natives: [], hostedView: kind == "hosted" ? hosted : nil)
            }
            defer { for row in rows.values { for layer in row.layers { layer.removeFromSuperlayer() } } }
            let empty = LoomRowMotionPlan()
            func finish() {
                motion.end(empty, view: view, targets: { _, _ in rows })
            }
            func cycle() {
                motion.begin(view: view, targets: { _, _ in rows })
                finish()
            }
            let removing: Set<AnyHashable> = kind == "primary" ? [0, 1] : []
            motion.begin(view: view, removing: removing, targets: { _, _ in rows })
            XCTAssertTrue(motion.isActive)
            let full = try storage(motion, rows: 32, frames: kind == "parts" ? 128 : 0, images: removing.count)
            finish()
            XCTAssertFalse(motion.isActive)
            let reset = try storage(motion, rows: 0, frames: 0, images: 0)
            for _ in 0 ..< 16 { cycle() }
            var samples: [UInt64] = []
            for _ in 0 ..< 9 {
                let elapsed: UInt64 = autoreleasepool {
                    let start = DispatchTime.now().uptimeNanoseconds
                    for _ in 0 ..< 64 { cycle() }
                    return DispatchTime.now().uptimeNanoseconds - start
                }
                samples.append(elapsed / 64)
            }
            XCTAssertFalse(motion.isActive)
            _ = try storage(motion, rows: 0, frames: 0, images: 0)
            let times = samples.map { String($0) }.joined(separator: ",")
            print("ROWCOST \(kind) \(full.0) \(reset.0) \(full.1) \(reset.1) \(times)")
        }
    }
}
