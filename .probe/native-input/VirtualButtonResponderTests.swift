#if os(macOS) && !LOOM_PORTABLE
import AppKit
import XCTest
@testable import LoomCompiler
@testable import LoomCore
@testable import LoomUI

final class VirtualButtonResponderTests: LoomUITestCase {
    private final class OtherResponder: NSView {
        var veto = false
        override var acceptsFirstResponder: Bool { true }
        override func resignFirstResponder() -> Bool { !veto && super.resignFirstResponder() }
    }

    private struct Fixture {
        let window: NSWindow
        let view: LoomView
        let other: OtherResponder
        let origin: Element
        let scroll: Element
        let rows: Element
    }

    private func fixture(forward: Bool) throws -> Fixture {
        let container = forward ? "ScrollView(anchor: .bottom)" : "ScrollView"
        let document = try LoomCompiler.compile(#"""
        VStack(spacing: 0) {
            Button("Before") {}.frame(height: 32).id("before")
            \#(container) {
                List(spacing: 0) {
                    for i in range(200) key i {
                        Button("Item") {}.frame(height: 32).id("row\(i)")
                    }
                }
            }.frame(height: 128).contentInsets(top: 14, bottom: 22).id("scroll")
            Button("After") {}.frame(height: 32).id("after")
        }
        """#, trust: .app)
        let frame = NSRect(x: 0, y: 0, width: 300, height: 192)
        _ = NSApplication.shared
        let host = NSView(frame: frame)
        let window = keepWindow(host, deferred: true)
        let view = LoomView(document: document, frame: frame, trust: .app, rendersInitially: false)
        let other = OtherResponder(frame: .zero)
        host.addSubview(view)
        host.addSubview(other)
        view.updateNow()
        let origin = try XCTUnwrap(view.element(id: forward ? "before" : "after"))
        let scroll = try XCTUnwrap(view.element(id: "scroll"))
        let rows = try XCTUnwrap(view.runtime.lazyForEaches.first)
        view.focus(origin)
        XCTAssertTrue(window.firstResponder === view)
        XCTAssertEqual(scroll.contentInsetTop, 14)
        XCTAssertEqual(scroll.contentInsetBottom, 22)
        XCTAssertGreaterThan(scroll.maxScrollOffset, scroll.frame.height)
        XCTAssertEqual(scroll.scrollOffset.y, forward ? scroll.maxScrollOffset : 0, accuracy: 0.5)
        XCTAssertEqual(rows.rowCount, 200)
        XCTAssertNotNil(rows.lazyRows?[forward ? 199 : 0])
        XCTAssertNil(rows.lazyRows?[forward ? 0 : 199])
        return Fixture(window: window, view: view, other: other, origin: origin, scroll: scroll, rows: rows)
    }

    private func tab(_ f: Fixture, forward: Bool) throws {
        let event = try XCTUnwrap(NSEvent.keyEvent(with: .keyDown, location: .zero,
            modifierFlags: forward ? [] : [.shift], timestamp: 0, windowNumber: f.window.windowNumber,
            context: nil, characters: "\t", charactersIgnoringModifiers: "\t", isARepeat: false, keyCode: 48))
        let responder = try XCTUnwrap(f.window.firstResponder)
        XCTAssertTrue(responder === f.view)
        responder.keyDown(with: event)
    }

    func testTabAndBacktabRevealBothVirtualEndsInsideTheInsets() throws {
        for forward in [true, false] {
            let f = try fixture(forward: forward)
            let edge = forward ? 0 : 199
            let offset = f.scroll.scrollOffset.y
            try tab(f, forward: forward)
            let button = try XCTUnwrap(f.rows.lazyRows?[edge]?.children.first)
            XCTAssertEqual(button.style.id, "row\(edge)")
            XCTAssertNotEqual(f.scroll.scrollOffset.y, offset)
            f.view.updateNow()
            XCTAssertTrue(f.window.firstResponder === f.view)
            XCTAssertTrue(f.view.focused === button)
            XCTAssertTrue(f.rows.lazyRows?[edge]?.children.first === button)
            let frame = f.view.absoluteFrame(button)
            let viewport = f.view.absoluteFrame(f.scroll)
            XCTAssertGreaterThan(frame.height, 0)
            XCTAssertGreaterThanOrEqual(frame.minY, viewport.minY + f.scroll.contentInsetTop - 0.5)
            XCTAssertLessThanOrEqual(frame.maxY, viewport.maxY - f.scroll.contentInsetBottom + 0.5)
            XCTAssertFalse(f.view.focusRing.isHidden)
            XCTAssertEqual(f.view.focusRing.frame, frame.insetBy(dx: -3, dy: -3))
            try tab(f, forward: !forward)
            XCTAssertTrue(f.view.focused === f.origin)
            XCTAssertTrue(f.window.firstResponder === f.view)
        }
    }

    func testAnUpdateThatHandsOffTheResponderCancelsThePendingReveal() throws {
        let f = try fixture(forward: false)
        let offset = f.scroll.scrollOffset
        f.view.onUpdate = { _ in
            f.view.onUpdate = nil
            XCTAssertTrue(f.window.makeFirstResponder(f.other))
        }
        defer { f.view.onUpdate = nil }
        try tab(f, forward: false)
        XCTAssertNotNil(f.rows.lazyRows?[199])
        XCTAssertTrue(f.window.firstResponder === f.other)
        XCTAssertTrue(f.view.focused === f.origin)
        XCTAssertEqual(f.scroll.scrollOffset, offset)
    }

    func testRefusedResponderTransferDoesNotMoveFocusOrScrollToRow199() throws {
        let f = try fixture(forward: false)
        XCTAssertTrue(f.window.makeFirstResponder(f.other))
        f.other.veto = true
        defer { f.other.veto = false }
        guard !f.window.makeFirstResponder(f.view), f.window.firstResponder === f.other else {
            return XCTFail("The window did not honor the incumbent responder's veto")
        }
        XCTAssertTrue(f.view.focused === f.origin)
        let offset = f.scroll.scrollOffset
        f.view.moveFocus(forward: false)
        XCTAssertTrue(f.window.firstResponder === f.other)
        XCTAssertTrue(f.view.focused === f.origin)
        XCTAssertEqual(f.scroll.scrollOffset, offset)
    }
}
#endif

#if os(macOS) && !LOOM_PORTABLE
extension VirtualButtonResponderTests {
    func testLogicalFocusChangeDuringLayoutWinsWithTheSameResponder() throws {
        let f = try fixture(forward: false)
        let chosen = try XCTUnwrap(f.view.element(id: "before"))
        let initial = f.scroll.scrollOffset
        var changed = false
        f.view.onUpdate = { _ in
            f.view.onUpdate = nil
            XCTAssertTrue(f.window.firstResponder === f.view)
            XCTAssertTrue(f.view.focused === f.origin)
            XCTAssertNotNil(f.rows.lazyRows?[199])
            f.view.focus(chosen)
            XCTAssertTrue(f.window.firstResponder === f.view)
            changed = true
        }
        defer { f.view.onUpdate = nil }
        try tab(f, forward: false)
        XCTAssertTrue(changed)
        XCTAssertTrue(f.window.firstResponder === f.view)
        XCTAssertTrue(f.view.focused === chosen)
        XCTAssertEqual(f.scroll.scrollOffset, initial)
        XCTAssertFalse(f.view.focusRing.isHidden)
        XCTAssertEqual(f.view.focusRing.frame, f.view.absoluteFrame(chosen).insetBy(dx: -3, dy: -3))
    }
}
#endif

#if os(macOS) && !LOOM_PORTABLE
extension VirtualButtonResponderTests {
    func testRefreshingTheContextRestoresTheVisibleVirtualFocusRing() throws {
        let f = try fixture(forward: true)
        try tab(f, forward: true)
        f.view.updateNow()
        let row = try XCTUnwrap(f.rows.lazyRows?[0]?.children.first)
        let ring = f.view.focusRing
        XCTAssertTrue(f.view.focused === row)
        XCTAssertTrue(ring.superlayer === f.view.content)
        XCTAssertFalse(ring.isHidden)
        ring.zPosition = 0
        ring.borderColor = nil
        f.view.refreshContext(LoomUIContext(theme: .light, localize: { $0 }), documentWasExplicit: false)
        f.view.updateNow()
        XCTAssertTrue(f.view.focused === row)
        XCTAssertTrue(f.window.firstResponder === f.view)
        XCTAssertEqual(f.view.content.sublayers?.filter { $0 === ring }.count, 1)
        XCTAssertFalse(ring.isHidden)
        XCTAssertEqual(ring.zPosition, 1000)
        XCTAssertNotNil(ring.borderColor)
        XCTAssertEqual(ring.frame, f.view.absoluteFrame(row).insetBy(dx: -3, dy: -3))
    }

    func testLayoutAloneDoesNotInstallARingAndClearingFocusKeepsItHidden() throws {
        let f = try fixture(forward: false)
        let ring = f.view.focusRing
        XCTAssertTrue(f.view.focused === f.origin)
        XCTAssertTrue(ring.superlayer === f.view.content)
        ring.removeFromSuperlayer()
        f.view.placeFocusRing()
        XCTAssertNil(ring.superlayer)
        f.view.focus(nil)
        XCTAssertTrue(ring.isHidden)
        f.view.placeFocusRing(install: true)
        XCTAssertTrue(ring.isHidden)
        XCTAssertNil(ring.superlayer)
        f.view.focus(f.origin)
        XCTAssertTrue(f.view.focused === f.origin)
        XCTAssertFalse(ring.isHidden)
        XCTAssertTrue(ring.superlayer === f.view.content)
        XCTAssertEqual(ring.frame, f.view.absoluteFrame(f.origin).insetBy(dx: -3, dy: -3))
        f.view.focus(nil)
        f.view.refreshContext(LoomUIContext(theme: .light, localize: { $0 }), documentWasExplicit: false)
        XCTAssertNil(f.view.focused)
        XCTAssertTrue(ring.isHidden)
    }
}
#endif
