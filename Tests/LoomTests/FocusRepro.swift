import LoomCompiler
@testable import LoomCore
import LoomGeometry
import XCTest

final class FocusRepro: XCTestCase {
    private func check(forward: Bool, virtualized: Bool) throws {
        let document = try LoomCompiler.compile("""
        VStack(spacing: 0) {
            Button("Before") {}.id("before")
            ScrollView {
                List(spacing: 0) {
                    for i in range(200) key i {
                        Button("Item") {}.frame(height: 32).id("row\\(i)")
                    }
                }
            }.frame(height: 96)
            Button("After") {}.id("after")
        }
        """)
        let session = LoomLayoutSession(document: document, measurer: FixedMeasurer(), visibleRowsOnly: virtualized)
        let size = CGSize(width: 300, height: 200)
        let root = session.layout(in: size)
        if forward {
            let scroll = try XCTUnwrap(LoomFocusTraversal.firstScroll(in: root))
            scroll.scrollOffset.y = scroll.maxScrollOffset
            for _ in 0..<3 { _ = session.layout(in: size) }
        }
        if virtualized {
            let rows = try XCTUnwrap(session.runtime.lazyForEaches.first)
            XCTAssertGreaterThan(rows.children.count, 0)
            XCTAssertEqual(rows.rowCount, 200)
            XCTAssertLessThan(rows.children.count, 200)
            XCTAssertNil(rows.lazyRows?[forward ? 0 : 199])
        }
        func stops(keeping current: Element? = nil) -> [Element] {
            session.realizeAllRows(containing: [.textField, .searchField, .tokenField, .codeField, .keyEntry, .timePicker])
            return LoomFocusTraversal.order(in: session.runtime, keeping: current) { $0.kind == .button }
        }
        let current = try XCTUnwrap(LoomFocusTraversal.next(in: stops(), after: nil, forward: forward))
        XCTAssertEqual(current.style.id, forward ? "before" : "after")
        let order = stops(keeping: current)
        XCTAssertEqual(LoomFocusTraversal.next(in: order, after: current, forward: !forward)?.style.id, forward ? "after" : "before")
        let target = LoomFocusTraversal.next(in: order, after: current, forward: forward)
        XCTAssertEqual(target?.style.id, forward ? "row0" : "row199", "Stops: \(order.map { $0.style.id })")
    }

    func testFullLayout() throws {
        try check(forward: false, virtualized: false)
        try check(forward: true, virtualized: false)
    }

    func testShiftTabFromAfterAtTop() throws {
        try check(forward: false, virtualized: true)
    }

    func testTabFromBeforeAfterScrollingDown() throws {
        try check(forward: true, virtualized: true)
    }
}
