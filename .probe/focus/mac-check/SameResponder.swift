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
