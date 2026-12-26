@testable import LoomDesktop
@testable import LoomRenderer
import LoomCompiler
import LoomCore
import LoomNavigation
@testable import LoomUI
import XCTest

final class HostedPrimarySelectionTests: HostedEditorTestCase {
    private let offer = Screen.offerSelection, paste = Screen.pasteSelection
    private var page: LoomView!
    private var offered: [String] = []
    private var pastes = 0

    override func setUpWithError() throws {
        try super.setUpWithError()
        Screen.offerSelection = { [unowned self] in offered.append($0) }
        Screen.pasteSelection = { [unowned self] in pastes += 1 }
        let source = "state name = \"\"\nstate locked = false\nTextField(text: $name).secure(locked).fillWidth().frame(height: 40).id(\"field\")"
        page = LoomView(document: try LoomCompiler.compile(source), frame: CGRect(x: 20, y: 10, width: 200, height: 40), trust: .app)
        try mountEditor(frame: CGRect(x: 20, y: 100, width: 300, height: 160), extra: [page])
        editor.setAttributedText(NSAttributedString(string: "one two\nthree four", attributes: editor.typingAttributes))
        settle()
    }

    override func tearDown() {
        (Screen.offerSelection, Screen.pasteSelection) = (offer, paste)
        page = nil
        super.tearDown()
    }

    private func point(_ index: Int) -> CGPoint {
        let caret = view.convert(editor.caretRect(at: index), to: nil)
        return CGPoint(x: caret.minX, y: caret.midY)
    }

    private func press(_ start: CGPoint, to end: CGPoint? = nil, button: UInt32 = 0, clicks: UInt32 = 1, modifiers: UInt32 = 0) {
        let end = end ?? start
        mouse(1, Float(start.x), Float(start.y), button, clicks, modifiers)
        if end != start { mouse(0, Float(end.x), Float(end.y), button + 1, 1, modifiers) }
        mouse(2, Float(end.x), Float(end.y), button, clicks, modifiers)
        settle()
    }

    private var session: UInt32 { Screen.nextSession() - 1 }

    private func pasted(_ text: String, session: UInt32? = nil) { XCTAssertTrue(stage.takesText(4, session: session ?? self.session, text: text)) }

    func testAMouseSelectionInAnEditorIsOffered() {
        press(point(4))
        XCTAssertEqual(offered, [])
        press(point(4), to: point(7))
        press(point(9), clicks: 2)
        press(point(4), to: point(13))
        XCTAssertEqual(offered, ["two", "three", "two\nthree"])
        press(point(0))
        press(point(3), modifiers: 1)
        XCTAssertEqual(offered.dropFirst(3), ["one"])
        editor.select(NSRange(location: 0, length: 7))
        settle()
        XCTAssertEqual(offered.count, 4)
    }

    func testAKeyboardSelectionInAnEditorIsOffered() {
        press(point(7))
        XCTAssertEqual(offered, [])
        XCTAssertTrue(stage.takesKey("home", modifiers: 1))
        XCTAssertEqual(offered, ["one two"])
        XCTAssertTrue(stage.takesKey("left", modifiers: 0))
        XCTAssertTrue(stage.takesKey("c", modifiers: 16))
        XCTAssertEqual(offered, ["one two"])
        XCTAssertTrue(stage.takesKey("a", modifiers: 16))
        XCTAssertEqual(offered, ["one two", "one two\nthree four"])
    }

    func testASecureEditorOffersNothingByMouseOrKey() {
        view.setAccessibilitySubrole(.secureTextField)
        press(point(4), to: point(7))
        XCTAssertTrue(stage.takesKey("home", modifiers: 1))
        XCTAssertTrue(stage.takesKey("a", modifiers: 16))
        XCTAssertEqual(offered, [])
    }

    func testAnEditorOffersWhatIsSelectedWhenThePointerLeavesIt() {
        press(point(14), to: CGPoint(x: 390, y: 290))
        XCTAssertEqual(offered, ["four"])
    }

    func testStyledTextIsOfferedAsPlainText() {
        let text = NSMutableAttributedString(string: "plain bold", attributes: editor.typingAttributes)
        text.addAttribute(.font, value: LoomFont.boldSystemFont(ofSize: 15), range: NSRange(location: 6, length: 4))
        var picture = editor.typingAttributes
        picture[.attachment] = LoomTextInlineAttachment(identifier: "smile", size: CGSize(width: 18, height: 18), text: ":)")
        text.append(NSAttributedString(string: "\u{fffc}", attributes: picture))
        editor.setAttributedText(text)
        settle()
        press(point(3), to: point(11))
        XCTAssertEqual(offered, ["in bold:)"])
    }

    func testAMiddleClickPastesIntoAnEditorAtThePointer() {
        press(point(3), button: 2)
        XCTAssertEqual(pastes, 1)
        XCTAssertTrue(stage.isTyping)
        XCTAssertEqual(editor.selection, NSRange(location: 3, length: 0))
        let session = session
        pasted(" and a half", session: session)
        XCTAssertEqual(editor.string, "one and a half two\nthree four")
        press(point(0), to: point(3))
        press(point(24), button: 2)
        pasted(" times", session: session)
        XCTAssertEqual(editor.string, "one and a half two\nthree times four")
        XCTAssertEqual(offered, ["one"])
    }

    func testAMiddleClickMovesTheKeysFromAFieldToTheEditor() {
        XCTAssertTrue(page.focusField(id: "field"))
        settle()
        XCTAssertFalse(stage.isTyping)
        press(point(18), button: 2)
        XCTAssertTrue(stage.isTyping)
        pasted("!")
        XCTAssertEqual(editor.string, "one two\nthree four!")
        XCTAssertEqual(page.runtime.value(of: "name"), .string(""))
    }

    func testAMiddleClickEndsACompositionBeforeItPastes() {
        press(point(18))
        XCTAssertTrue(stage.takesText(1, session: session, text: "ni", selected: 2..<2))
        press(point(0), button: 2)
        pasted("zero ")
        XCTAssertEqual(editor.string, "zero one two\nthree fourni")
        XCTAssertEqual(editor.markedRange.location, NSNotFound)
    }

    func testAMiddleClickLeavesAnEditorThatOnlyShows() {
        editor.isEditable = false
        press(point(3), button: 2)
        XCTAssertFalse(stage.isTyping)
        XCTAssertEqual(pastes, 0)
        press(point(4), to: point(7))
        XCTAssertEqual(offered, ["two"])
    }

    func testAMiddleClickPastesNothingWhereTheSystemHasNoSelection() {
        (Screen.offerSelection, Screen.pasteSelection) = (nil, nil)
        press(point(3), button: 2)
        XCTAssertFalse(stage.isTyping)
        XCTAssertEqual(editor.selection.length, 0)
        press(point(4), to: point(7))
        XCTAssertEqual(editor.selection, NSRange(location: 4, length: 3))
    }

    func testOnlyTheMainButtonPressesAViewAndDragsASelection() {
        var kinds: [LoomEventKind] = []
        view.onHostPrimaryPointer = { event, _ in
            kinds.append(event.eventKind)
            return true
        }
        for button: UInt32 in [2, 3] { press(point(4), to: point(7), button: button) }
        XCTAssertEqual(kinds, [])
        press(point(4), to: point(7))
        XCTAssertEqual(kinds, [.primaryDown, .primaryDragged, .primaryUp])
    }

    func testExternalTextHoversAndDropsIntoHostedEditorAndNestedField() throws {
        let screen = stage.screen
        let target = point(4)
        screen.carry(DraggedContent(text: ""))
        screen.dragFiles(to: target)
        settle()
        XCTAssertEqual(editor.dropCaretIndex, 4)
        screen.dragFiles(to: CGPoint(x: 390, y: 290))
        XCTAssertNil(editor.dropCaretIndex)
        screen.dragFiles(to: target)
        XCTAssertEqual(editor.dropCaretIndex, 4)
        screen.dragFiles(to: nil)
        XCTAssertNil(editor.dropCaretIndex)

        screen.carry(DraggedContent(text: "big "))
        XCTAssertTrue(screen.dropFiles(at: target))
        settle()
        XCTAssertNil(editor.dropCaretIndex)
        XCTAssertEqual(editor.string, "one big two\nthree four")
        XCTAssertEqual(editor.selection, NSRange(location: 4, length: 4))
        XCTAssertTrue(stage.isTyping)
        XCTAssertTrue(editor.performCommand("undo:"))
        XCTAssertEqual(editor.string, "one two\nthree four")

        screen.carry(DraggedContent(text: ""))
        screen.dragFiles(to: fieldPoint)
        let pageScreen = try XCTUnwrap(page.surface as? Screen)
        XCTAssertNotNil(pageScreen.painter.fieldDrop)
        insertHello()
        XCTAssertNil(pageScreen.painter.fieldDrop)
        XCTAssertEqual(page.runtime.value(of: "name"), .string("hello"))
        XCTAssertFalse(stage.isTyping)

        editor.isEditable = false
        screen.carry(DraggedContent(text: ""))
        screen.dragFiles(to: target)
        XCTAssertNil(editor.dropCaretIndex)
        screen.carry(DraggedContent(text: "nope"))
        XCTAssertFalse(screen.dropFiles(at: target))
        XCTAssertEqual(editor.string, "one two\nthree four")

        editor.isEditable = true
        let cover = LoomHostView(frame: window.root.bounds)
        window.root.addSubview(cover)
        settle()
        screen.carry(DraggedContent(text: "blocked"))
        XCTAssertFalse(screen.dropFiles(at: target))
        XCTAssertFalse(screen.dropFiles(at: fieldPoint))
        XCTAssertEqual(editor.string, "one two\nthree four")
        XCTAssertEqual(page.runtime.value(of: "name"), .string("hello"))
    }

    private var fieldPoint: CGPoint { CGPoint(x: 60, y: 30) }

    private func insertHello() {
        stage.screen.carry(DraggedContent(text: "hello"))
        XCTAssertTrue(stage.screen.dropFiles(at: fieldPoint))
        settle()
    }

    private func mouseDrag(from start: CGPoint, to end: CGPoint, releaseAt: CGPoint? = nil, afterLift: () -> Void, over: () -> Void) {
        let (board, copy) = (Screen.dragBoard, Screen.copy)
        defer { (Screen.dragBoard, Screen.copy) = (board, copy) }
        Screen.dragBoard = ("local.test", { _, _ in XCTFail("Local drag wrote the drag board") })
        Screen.copy = { _ in XCTFail("Local drag wrote the clipboard"); return false }
        mouse(1, Float(start.x), Float(start.y), 0, 1, 0)
        mouse(0, Float(start.x + 10), Float(start.y), 1, 1, 0)
        afterLift()
        mouse(0, Float(end.x), Float(end.y), 1, 1, 0)
        settle()
        over()
        let release = releaseAt ?? end
        mouse(2, Float(release.x), Float(release.y), 0, 1, 0)
        settle()
    }

    private func fromEditor(over: () -> Void = {}) {
        press(point(0))
        press(point(4), to: point(7))
        XCTAssertEqual(editor.selection, NSRange(location: 4, length: 3))
        mouseDrag(from: point(5), to: fieldPoint, afterLift: {
            XCTAssertEqual(editor.draggedRange, NSRange(location: 4, length: 3))
        }, over: over)
        XCTAssertEqual(editor.string, "one two\nthree four")
        XCTAssertEqual(editor.selection, NSRange(location: 4, length: 3))
        XCTAssertNil(editor.draggedRange)
    }

    private func fromField(releaseAt: CGPoint? = nil, over: () -> Void = {}) throws {
        let end = point(4)
        insertHello()
        let source = try XCTUnwrap(page.surface as? Screen)
        let field = try XCTUnwrap(source.painter.field)
        XCTAssertEqual(field.edit.selected, "hello")
        let element = try XCTUnwrap(field.element)
        let caret = FieldLayout(element, source.type, field: field, texts: source.painter.texts).caret(2)
        let start = page.convert(source.window(element).apply(CGPoint(x: caret.minX, y: caret.midY)), to: nil)
        mouseDrag(from: start, to: end, releaseAt: releaseAt, afterLift: {
            XCTAssertTrue(source.painter.textDrag?.isActive == true)
        }, over: over)
        XCTAssertEqual(page.runtime.value(of: "name"), .string("hello"))
        XCTAssertNil(source.painter.textDrag)
        XCTAssertNil(editor.dropCaretIndex)
    }

    func testSelectionFromEditorToSiblingField() throws {
        let screen = try XCTUnwrap(page.surface as? Screen)
        fromEditor { XCTAssertNotNil(screen.painter.fieldDrop) }
        XCTAssertNil(screen.painter.fieldDrop)
        XCTAssertEqual(page.runtime.value(of: "name"), .string("two"), "editor-to-field")
        XCTAssertEqual(screen.painter.field?.edit.selected, "two")
        XCTAssertEqual(screen.painter.field?.edit.undoDepth, 1)
        XCTAssertFalse(stage.isTyping)
        XCTAssertEqual(page.focusedFieldId, "field")
        XCTAssertTrue(stage.screen.editing)
        screen.key("z", modifiers: 18)
        XCTAssertEqual(page.runtime.value(of: "name"), .string(""))
    }

    func testSelectionFromFieldToSiblingEditor() throws {
        try fromField { XCTAssertEqual(editor.dropCaretIndex, 4) }
        XCTAssertEqual(editor.string, "one hellotwo\nthree four", "field-to-editor")
        XCTAssertEqual(editor.selection, NSRange(location: 4, length: 5))
        XCTAssertTrue(stage.isTyping)
        XCTAssertTrue(window.focusTarget === view)
        XCTAssertFalse(stage.screen.editing)
        XCTAssertTrue(editor.performCommand("undo:"))
        XCTAssertEqual(editor.string, "one two\nthree four")
    }

    func testOnlyTheRegisteredEditorInTheFormCanExchangeTextWithItsRecipientField() throws {
        let comment = NativeControlStageTests.Input()
        comment.focusTarget = nil
        page.removeFromSuperview()
        view.removeFromSuperview()
        view.frame.origin = .zero
        comment.field.addSubview(view)
        let context = LoomUIContext(theme: .light, localize: { $0 }, nativeControls: [.textField],
                                    makeNativeControl: { element, _ in element.kind == .textField ? comment : nil })
        let form = try LoomCompiler.compile("""
        state name = ""
        VStack(spacing: 0) {
            TokenField("To", text: $name, tokens: []).frame(width: 300, height: 40).id("field")
            TextField("Comment").frame(width: 300, height: 160).id("comment")
        }
        """)
        page = LoomView(document: form, context: context, frame: CGRect(x: 20, y: 10, width: 300, height: 200), trust: .app)
        window.root.addSubview(page)
        settle()
        XCTAssertTrue(view.isDescendant(of: page))
        fromEditor()
        XCTAssertEqual(page.runtime.value(of: "name"), .string(""))
        comment.focusTarget = view
        fromEditor()
        XCTAssertEqual(page.runtime.value(of: "name"), .string("two"))
        page.runtime.set("name", .string(""))
        settle()
        try fromField { XCTAssertEqual(editor.dropCaretIndex, 4) }
        XCTAssertEqual(editor.string, "one hellotwo\nthree four")
    }

    func testEscapeCancelsBothCrossViewTransfers() throws {
        try checkFieldCaretCleared { XCTAssertTrue(stage.takesKey("escape", modifiers: 0)) }
        try checkEditorCaretCleared { XCTAssertTrue(stage.takesKey("escape", modifiers: 0)) }
    }

    func testEscapeStillCancelsAfterTheFieldDragLeavesTheEditor() throws {
        try fromField {
            XCTAssertEqual(editor.dropCaretIndex, 4)
            mouse(0, 390, 290, 1, 1, 0)
            XCTAssertNil(editor.dropCaretIndex)
            XCTAssertTrue(stage.takesKey("escape", modifiers: 0))
        }
        XCTAssertEqual(editor.string, "one two\nthree four")
    }

    func testLocalTransfersDoNotCrossUntrustedOrUserDocuments() throws {
        for trust in [LoomTrust.user, .untrusted] {
            for host in [try XCTUnwrap(page), try XCTUnwrap(view)] {
                host.trust = trust
                settle()
                fromEditor()
                XCTAssertEqual(page.runtime.value(of: "name"), .string(""))
                try fromField()
                XCTAssertEqual(editor.string, "one two\nthree four")
                host.trust = .app
                page.runtime.set("name", .string(""))
                settle()
            }
        }
        let screen = try XCTUnwrap(page.surface as? Screen)
        fromEditor {
            XCTAssertNotNil(screen.painter.fieldDrop)
            page.trust = .user
        }
        XCTAssertEqual(page.runtime.value(of: "name"), .string(""))
        XCTAssertNil(screen.painter.fieldDrop)
        page.trust = .app
    }

    private func checkFieldCaretCleared(by detach: () -> Void) throws {
        let screen = try XCTUnwrap(page.surface as? Screen)
        fromEditor {
            XCTAssertNotNil(screen.painter.fieldDrop)
            detach()
            XCTAssertNil(screen.painter.fieldDrop)
        }
        XCTAssertEqual(page.runtime.value(of: "name"), .string(""))
    }

    private func checkEditorCaretCleared(by detach: () -> Void) throws {
        try fromField {
            XCTAssertEqual(editor.dropCaretIndex, 4)
            detach()
            XCTAssertNil(editor.dropCaretIndex)
        }
        XCTAssertEqual(editor.string, "one two\nthree four")
    }

    func testDetachingTheSourceClearsTheTargetCaret() throws {
        try checkFieldCaretCleared { editor.detach() }
    }

    func testHidingAndRestoringTheEditorAbandonsItsDrag() throws {
        try checkFieldCaretCleared {
            view.isHidden = true
            view.isHidden = false
            XCTAssertNil(editor.draggedRange)
        }
    }

    func testRestoringEditabilityDoesNotResumeAnEditorDrag() throws {
        try checkFieldCaretCleared {
            editor.isEditable = false
            XCTAssertNil(editor.draggedRange)
            editor.isEditable = true
        }
    }

    func testSecuringAFieldAbandonsItsDrag() throws {
        try checkEditorCaretCleared {
            page.runtime.set("locked", .bool(true))
            settle()
        }
    }

    func testDetachingTheFieldSourceClearsTheEditorCaret() throws {
        try checkEditorCaretCleared { page.removeFromSuperview() }
    }

    func testRemovingTheFieldTargetClearsItsCaretBeforeRelease() throws {
        try checkFieldCaretCleared { page.removeFromSuperview() }
    }

    func testRemovingTheEditorTargetClearsItsCaretBeforeRelease() throws {
        try checkEditorCaretCleared { view.removeFromSuperview() }
    }

    func testReleaseOverPaintedPaneEndsTheFieldDragAndLeavesTheNextClickAlone() throws {
        let pane = TestSheet(frame: CGRect(x: 330, y: 100, width: 60, height: 60))
        let inside = CGPoint(x: 350, y: 120)
        window.root.addSubview(pane)
        settle()
        try fromField(releaseAt: inside) { XCTAssertEqual(editor.dropCaretIndex, 4) }
        XCTAssertEqual(editor.string, "one two\nthree four")
        XCTAssertTrue(pane.heard.isEmpty)
        press(inside)
        XCTAssertEqual(pane.heard, [1, 2])
        XCTAssertTrue(window.focusTarget === pane)
    }

    func testLocalDragDoesNotDropIntoARejectedViewOrGeneralDropHandler() throws {
        func checkCover(_ cover: LoomHostView, in parent: LoomHostView? = nil, field: LoomView? = nil, style: String = "") {
            (parent ?? window.root).addSubview(cover)
            settle()
            fromEditor()
            if let field { XCTAssertEqual(field.runtime.value(of: "name"), .string(""), style) }
            XCTAssertEqual(page.runtime.value(of: "name"), .string(""), style)
            cover.removeFromSuperview()
            settle()
        }
        for style in [".secure()", ".disabled(true)", ".allow(\"[a-c]\")", ".dropKinds(\"text\").onDrop { emit(\"wrong\") }"] {
            let document = try LoomCompiler.compile("state name = \"\"\nTextField(text: $name)\(style).fillWidth().frame(height: 40).id(\"field\")")
            let blocked = LoomView(document: document, frame: page.frame, trust: .app)
            blocked.onEmit = { _, _ in XCTFail("A local selection reached a general drop handler") }
            checkCover(blocked, field: blocked, style: style)
        }
        checkCover(LoomHostView(frame: page.frame))
        checkCover(LoomHostView(frame: page.bounds), in: page)
        let document = LoomView(document: try LoomCompiler.compile("Text(\"other\")"), frame: page.frame, trust: .app)
        let nested = LoomView(document: try LoomCompiler.compile("state name = \"\"\nTextField(text: $name).fillWidth().frame(height: 40)"), frame: document.bounds, trust: .app)
        document.addSubview(nested)
        checkCover(document, field: nested)
        editor.isEditable = false
        try fromField()
        XCTAssertEqual(editor.string, "one two\nthree four")
    }
}
