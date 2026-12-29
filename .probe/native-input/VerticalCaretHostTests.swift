import AppKit
import XCTest
@testable import LoomUI

final class VerticalCaretHostTests: XCTestCase {
    private func checkDirection(_ down: Bool) throws {
        let (editor, view, window) = textKitEditor(CGSize(width: 300, height: 160), inset: CGSize(width: 6, height: 4))
        defer { editor.detach(); withExtendedLifetime(window) {} }
        let (text, origin, target) = down ? ("abc x\nabc שלום def", 4, 14) : ("abc שלום def\nabc x", 17, 8)
        editor.setAttributedText(NSAttributedString(string: text, attributes: [.font: NSFont.systemFont(ofSize: 15), .foregroundColor: NSColor.black]))
        let bounds = try XCTUnwrap(editor.lines.segments(of: NSRange(location: target - 1, length: 1)).first).bounds
        XCTAssertGreaterThan(bounds.width, 0)
        editor.select(NSRange(location: origin, length: 0))
        editor.verticalGoal = CGPoint(x: bounds.minX + bounds.width * 0.2, y: editor.caretRectInContainer(at: origin).midY)
        view.doCommand(by: down ? #selector(NSResponder.moveDown(_:)) : #selector(NSResponder.moveUp(_:)))
        XCTAssertEqual(view.selectedRange(), NSRange(location: target, length: 0))
        XCTAssertEqual(editor.caretRect(at: target).minX, bounds.minX + editor.textInset.width, accuracy: 1)
        view.doCommand(by: #selector(NSResponder.moveRight(_:)))
        XCTAssertEqual(view.selectedRange(), NSRange(location: target - 1, length: 0))
    }

    func testUpThenRightAtHebrewBoundary() throws { try checkDirection(false) }
    func testDownThenRightAtHebrewBoundary() throws { try checkDirection(true) }

    func testShiftUpKeepsTheWholeLineBreak() {
        let (editor, view, window) = textKitEditor(CGSize(width: 300, height: 160))
        defer { editor.detach(); withExtendedLifetime(window) {} }
        editor.setAttributedText(NSAttributedString(string: "abc\r\n\r\n", attributes: [.font: NSFont.systemFont(ofSize: 15)]))
        editor.select(NSRange(location: 7, length: 0))
        view.doCommand(by: #selector(NSResponder.moveUpAndModifySelection(_:)))
        XCTAssertEqual(view.selectedRange(), NSRange(location: 5, length: 2))
    }

    func testWrappedHebrewLineEndsOnItsLeftEdge() throws {
        let (editor, _, window) = textKitEditor(CGSize(width: 145, height: 160))
        defer { editor.detach(); withExtendedLifetime(window) {} }
        editor.setAttributedText(NSAttributedString(string: String(repeating: "א", count: 100), attributes: [.font: NSFont.systemFont(ofSize: 15)]))
        let end = NSMaxRange(editor.lines.line(at: 0).range)
        guard end > 0, end < 100 else { return XCTFail("Expected a soft wrap") }
        let last = try XCTUnwrap(editor.lines.segments(of: NSRange(location: end - 1, length: 1)).first)
        XCTAssertEqual(editor.caretRectInContainer(at: end, upstream: true).minX, last.bounds.minX, accuracy: 1)
    }
}
