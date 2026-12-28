#if os(macOS) && !LOOM_PORTABLE
import AppKit
import XCTest
@testable import LoomCompiler
@testable import LoomCore
@testable import LoomUI

final class VetoReflowTests: LoomUITestCase {
    private final class OtherResponder: NSView {
        var onVeto: (() -> Void)?
        private(set) var refusals = 0

        override var acceptsFirstResponder: Bool { true }

        override func resignFirstResponder() -> Bool {
            guard let onVeto else { return super.resignFirstResponder() }
            refusals += 1
            if refusals == 1 { onVeto() }
            return false
        }
    }

    private func refusedTransfer(_ update: @escaping (LoomView) -> Void) throws -> (LoomView, Element) {
        let document = try LoomCompiler.compile("""
        state showOrigin = true
        VStack(spacing: 0) {
            if showOrigin {
                Button("A") {}.frame(height: 32).id("origin")
            }
            Button("B") {}.frame(height: 32).id("target")
        }
        """, trust: .app)
        _ = NSApplication.shared
        let frame = NSRect(x: 0, y: 0, width: 300, height: 128)
        let host = NSView(frame: frame)
        let window = keepWindow(host, deferred: true)
        let view = LoomView(document: document, frame: frame, trust: .app, rendersInitially: false)
        let other = OtherResponder(frame: .zero)
        host.addSubview(view)
        host.addSubview(other)
        view.updateNow()
        let origin = try XCTUnwrap(view.element(id: "origin"))
        let target = try XCTUnwrap(view.element(id: "target"))
        XCTAssertNotEqual(view.absoluteFrame(origin).minY, view.absoluteFrame(target).minY)
        view.focus(origin)
        XCTAssertTrue(window.firstResponder === view)
        XCTAssertTrue(window.makeFirstResponder(other))
        XCTAssertTrue(window.firstResponder === other)
        XCTAssertTrue(view.focused === origin)
        XCTAssertNotNil(view.focusRing.superlayer)
        XCTAssertFalse(view.focusRing.isHidden)
        XCTAssertEqual(view.focusRing.frame, view.absoluteFrame(origin).insetBy(dx: -3, dy: -3))

        other.onVeto = { [weak view] in
            guard let view else { return XCTFail("Missing view during responder transfer") }
            var didUpdate = false
            view.onUpdate = { _ in didUpdate = true }
            defer { view.onUpdate = nil }
            update(view)
            XCTAssertTrue(didUpdate)
        }
        defer { other.onVeto = nil }
        view.focus(target)
        XCTAssertEqual(other.refusals, 1)
        XCTAssertTrue(window.firstResponder === other)
        return (view, origin)
    }

    func testVetoDuringForcedUpdateKeepsTheRingOnTheOriginalButton() throws {
        let (view, origin) = try refusedTransfer { $0.forceUpdate() }
        XCTAssertTrue(view.element(id: "origin") === origin)
        XCTAssertTrue(view.focused === origin)
        XCTAssertNotNil(view.focusRing.superlayer)
        XCTAssertFalse(view.focusRing.isHidden)
        XCTAssertEqual(view.focusRing.frame, view.absoluteFrame(origin).insetBy(dx: -3, dy: -3))
    }

    func testVetoRemovingTheOriginalButtonClearsFocusAndHidesTheRing() throws {
        let (view, origin) = try refusedTransfer { view in
            view.runtime.set("showOrigin", .bool(false))
            view.updateNow()
        }
        withExtendedLifetime(origin) {
            XCTAssertNil(view.element(id: "origin"))
            XCTAssertNotNil(view.element(id: "target"))
            XCTAssertNil(view.focused)
            XCTAssertTrue(view.focusRing.isHidden)
        }
    }
}
#endif
