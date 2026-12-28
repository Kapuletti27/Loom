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
