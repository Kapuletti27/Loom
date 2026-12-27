import Foundation
import XCTest
@testable import LoomUI

final class EdgeLayoutReuseTests: XCTestCase {
    func testDirectionsAfterEditsWidthAndStyleChanges() {
        let layout = TextEditorTypesetterLayout(width: 210)
        func check(_ label: String) {
            let n = layout.storage.length
            func verify() {
                for i in 0...n {
                    let expected = LoomWritingDirection.paragraphIsRightToLeft(layout.storage, at: i) ?? false
                    XCTAssertEqual(layout.isRightToLeft(at: i), expected, "\(label) at \(i)")
                }
            }
            verify()
            _ = layout.used
            verify()
            for line in layout.lines {
                if let bidi = layout.bidiLine(line.range, in: line) {
                    let expected = LoomWritingDirection.paragraphIsRightToLeft(layout.storage, at: line.range.location) ?? false
                    XCTAssertEqual(bidi.rightToLeftBase, expected, label)
                    let runs = bidi.rightToLeftRuns
                    XCTAssertEqual(layout.bidiLine(line.range, in: line)?.rightToLeftRuns, runs)
                }
            }
        }
        check("empty")
        layout.setText(TextEditorSample.plain("A אבגד B\nא abcd ב\n"))
        check("two directions, trailing newline")
        layout.replace(NSRange(location: 0, length: 1), with: TextEditorSample.plain("א"))
        check("reverse first paragraph")
        layout.replace(NSRange(location: 8, length: 1), with: TextEditorSample.plain(" "))
        check("join")
        layout.replace(NSRange(location: 8, length: 1), with: TextEditorSample.plain("\r\n"))
        check("CRLF split")
        layout.width = 32
        check("wrap")
        let old = layout.storage.string
        for direction in [false, true] {
            let forced = TextEditorSample.plain(old) { $0.baseIsRightToLeft = direction }
            layout.storage.setAttributes(forced.attributes(at: 0, effectiveRange: nil), range: NSRange(location: 0, length: layout.storage.length))
            check("style \(direction)")
        }
        layout.setText(TextEditorSample.plain("abc 123\u{2028}אב\n123\nאב x"))
        check("line separator")
        layout.setText(TextEditorSample.plain(""))
        check("erased")
    }
}
