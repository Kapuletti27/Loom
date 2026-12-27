@testable import LoomDesktop
@testable import LoomRenderer
import LoomCompiler
import LoomCore
import LoomNavigation
@testable import LoomUI
import XCTest

import Foundation

final class MixedCaretHostTests: HostedEditorTestCase {
    func testCaretOnBothSidesAndTiming() throws {
        let after = ProcessInfo.processInfo.environment["EDGE_BUILD"] == "after"
        try mountEditor(frame: CGRect(x: 20, y: 100, width: 300, height: 160))
        window.makeFirstResponder(view)
        for (text, name, left) in [("A אבגד B", "rtl-run", after ? 5 : 3), ("א abcd ב", "ltr-run", after ? 3 : 5), ("A abcd B", "latin", 3)] {
            editor.setAttributedText(NSAttributedString(string: text, attributes: editor.typingAttributes))
            settle()
            let selection = NSRange(location: 3, length: 2)
            let rects = [3,5].map { editor.caretRect(at: $0) }
            let x0 = rects[0].minX, x1 = rects[1].minX
            let visibleLeft = x0 < x1 ? 3 : 5
            XCTAssertGreaterThan(abs(x0 - x1), 0.5)
            XCTAssertEqual(visibleLeft, name == "rtl-run" ? 5 : 3)
            for (command, target) in [("moveLeft:",left),("moveRight:",8-left)] {
                editor.select(selection)
                XCTAssertTrue(editor.performCommand(command))
                XCTAssertEqual(editor.selection, NSRange(location: target, length: 0))
            }
            for end in [5,6] {
                editor.select(NSRange(location: end, length: 0))
                editor.move(3, extending: true, vertical: false)
                XCTAssertEqual(editor.selection, NSRange(location: 3, length: end-3))
                XCTAssertTrue(editor.performCommand("moveLeft:"))
                XCTAssertEqual(editor.selection.location, end == 5 ? left : (name == "ltr-run" ? 6 : 3))
            }
            if after {
                for (from, to) in [(3, 4), (5, 4)] {
                    let towardsLeft = (from == 3) == (left == 5)
                    for right in [false, true] {
                        editor.select(NSRange(location: from, length: 0))
                        XCTAssertTrue(editor.performCommand(towardsLeft ? "moveLeftAndModifySelection:" : "moveRightAndModifySelection:"))
                        XCTAssertEqual(editor.selection, NSRange(location: min(from, to), length: 1))
                        XCTAssertTrue(editor.performCommand(right ? "moveRight:" : "moveLeft:"))
                        let expected = right == towardsLeft ? from : to
                        XCTAssertEqual(editor.selection, NSRange(location: expected, length: 0))
                    }
                }
            }
            func batch() -> Double {
                let start = ProcessInfo.processInfo.systemUptime
                for i in 0..<200 {
                    editor.select(selection)
                    _ = editor.performCommand(i.isMultiple(of: 2) ? "moveLeft:" : "moveRight:")
                }
                return (ProcessInfo.processInfo.systemUptime - start) * 5000
            }
            _ = batch()
            let samples = (0..<7).map { _ in batch() }
            print("EDGE_TIMING after=\(after) case=\(name) positions=\(x0),\(x1) median_us=\(samples.sorted()[3]) values=\(samples)")
            XCTAssertEqual(editor.selection, NSRange(location: 8 - left,length: 0))
        }
    }
}
