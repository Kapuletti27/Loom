"""#3576. Exercise a real share.modal in an isolated, disposable Debug checkout.

Use with one detached full client and one detached packages/Loom per revision.
Pass --gitlink (client's original gitlink) and --loom (effective checkout SHA).
  prepare CLIENT_DIR    before a normal Debug build
  run CLIENT_DIR APP --expect unchanged|copied [--reverse]    under Xvfb after that build
  restore CLIENT_DIR    before switching the submodule or discarding the tree

This is the sample client's GPUI --shot event path. It does not measure native
OS drag, desktop idle CPU or Windows behavior. No system clipboard or real
accounts are needed. Inputs are chosen solely by ID and live selection, never
by coordinates supplied from outside. Repeating a run requires a fresh profile.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

CLIENT = "2b6e39183a425415f214e026d0407a61963d3e8c"
PAGES = "packages/TelegramHost/Sources/TelegramStart/StartPages.swift"
MAIN = "packages/TelegramHost/Sources/TelegramDesktop/main.swift"
CONTROLS = "Sources/LoomUI/Portable/PortableNativeControls.swift"
WORD = "loomeditortoken"
MARK = "share-drag-3576-"
REQUIRED = frozenset("""
oneForm visible boundEditor initialState isolated focussed selection sourceHit
captured lifted reachedTarget heldAtTarget unchangedBeforeUp released
sourcePreserved noRecipients
""".split())
OUTCOME = frozenset(("copied", "unchanged", "queryUpdated", "queryEmpty"))

EDITOR_ACCESS = "Sources/LoomUI/Renderer/EditorAccess.swift"
LEFT = "alpha "
RIGHT = "beta"
REVERSE_REQUIRED = REQUIRED | {"preDragClear", "targetIndex", "caretCleared", "queryStable"}
REVERSE_OUTCOME = frozenset(("copied", "unchanged", "hoverAtIndex", "hoverAbsent",
                             "selectionAtIndex", "editorFocused"))

# Temporary witness at the existing renderer boundary. Only selection geometry
# and checks against the public test word leave the renderer, never field values.
SOURCE = r"""
public protocol ShareSource3576: AnyObject {
    func selectionPoint3576(_ token: Element, word: String) -> CGPoint?
    func held3576(_ token: Element, word: String, lifted: Bool) -> Bool
    var dragEnded3576: Bool { get }
}

extension LoomView {
    @_spi(LoomTools) public var previewIndex3576: Int? {
        (documentTextInput as? LoomTypesetEditor)?.dropCaretIndex
    }
}
"""

WATCH = r"""
import LoomGeometry

extension Screen: ShareSource3576 {
    public func selectionPoint3576(_ token: Element, word: String) -> CGPoint? {
        guard token.kind == .tokenField, !Field.secret(token), !token.style.disabled,
              let field = painter.field, field.element === token, field.ownsInput,
              field.edit.text == word, field.edit.selected == word else { return nil }
        let layout = FieldLayout(token, type, field: field, texts: painter.texts)
        guard let box = layout.rects(field.edit.selection).first?.intersection(layout.area),
              !box.isNull, !box.isEmpty else { return nil }
        return window(token).apply(CGPoint(x: box.midX, y: box.midY))
    }

    public func held3576(_ token: Element, word: String, lifted: Bool) -> Bool {
        guard let drag = painter.textDrag, drag.source.element === token,
              drag.isCurrent(with: painter.field) else { return false }
        return drag.isActive == lifted && drag.text == word
    }

    public var dragEnded3576: Bool { painter.textDrag == nil }
}
"""

REVERSE_STEPS = r"""
        if reverse3576 {
            guard let witness = form.surface as? ShareSource3576 else { return finish() }
            let left = "__LEFT__", right = "__RIGHT__"
            let slot = left.utf16.count
            let sourceOK = token.style.text == word && form.runtime.value(of: "tokenText")?.asString == word
            let caption = form.runtime.value(of: "comment")?.asString
            let intact = editor.string == left + right && caption == left + right
            let query = form.runtime.value(of: "query")?.asString
            let tip = view.convert(middle(editor.caretRect(at: slot)), to: nil)
            func overSlot(_ point: CGPoint) -> Bool {
                let local = view.convert(point, from: nil)
                return root.bounds.contains(point) && root.hitTest(point) === view &&
                    form.rect(of: comment).contains(form.convert(point, from: nil)) &&
                    view.visibleRect.contains(local) && editor.index(at: local) == slot
            }
            switch dragStep3576 {
            case 0:
                dragFlags3576["isolated"] = true
                guard ready("initialState", sourceOK && intact && (query == "" || query == word)),
                      ready("preDragClear", witness.dragEnded3576 && view.previewIndex3576 == nil) else { return }
                dragPage3576 = form
                dragEditor3576 = view
                query3576 = query
                guard form.focusField(id: "tokenField", selectAll: true) else { return finish() }
            case 1:
                guard ready("focussed", form.focusedFieldId == "tokenField"),
                      ready("selection", form.surface.fieldSelection == (0..<word.utf16.count)) else { return }
                guard let local = witness.selectionPoint3576(token, word: word) else { return finish() }
                let source = form.convert(local, to: nil)
                guard ready("sourceHit", insideToken(source)),
                      ready("targetIndex", overSlot(tip)) else { return }
                dragSource3576 = source
                send(0, source)
                send(1, source)
            case 2:
                guard ready("captured", insideToken(pointer) && witness.held3576(token, word: word, lifted: false)) else { return }
                send(3, CGPoint(x: (dragSource3576.x + tip.x) / 2, y: (dragSource3576.y + tip.y) / 2))
            case 3:
                guard ready("lifted", witness.held3576(token, word: word, lifted: true)) else { return }
                guard overSlot(tip) else { return finish() }
                send(3, tip)
            case 4:
                guard ready("heldAtTarget", witness.held3576(token, word: word, lifted: true)),
                      ready("reachedTarget", overSlot(pointer)) else { return }
                guard sourceOK && intact && query == query3576 else { return finish() }
                dragFlags3576["hoverAtIndex"] = view.previewIndex3576 == slot
                dragFlags3576["hoverAbsent"] = view.previewIndex3576 == nil
                dragFlags3576["unchangedBeforeUp"] = true
                send(2, pointer)
            default:
                guard ready("released", witness.dragEnded3576 && view.released3576) else { return }
                dragWait3576 += 1
                if dragWait3576 < 16 { return }
                dragFlags3576["sourcePreserved"] = sourceOK
                dragFlags3576["noRecipients"] = isolated
                dragFlags3576["caretCleared"] = view.previewIndex3576 == nil
                dragFlags3576["queryStable"] = query != nil && query == query3576
                dragFlags3576["unchanged"] = intact
                let inserted = left + word + right
                dragFlags3576["copied"] = editor.string == inserted && caption == inserted
                dragFlags3576["selectionAtIndex"] = editor.selection == NSRange(location: slot, length: word.utf16.count) && editor.selectedText == word
                dragFlags3576["editorFocused"] = start.window.focusedTextInput === view
                return finish()
            }
            dragStep3576 += 1
            dragWait3576 = 0
            return
        }
""".replace("__LEFT__", LEFT).replace("__RIGHT__", RIGHT)

# A small, read-only test SPI beside the existing control registration.
# It cannot choose another form or deliver events.
BINDING = r"""
    @_spi(LoomTools) public func comment3576(_ comment: Element, token: Element) -> LoomView? {
        guard let window, comment.kind == .textField, token.kind == .tokenField,
              case .record = comment.style.rich,
              !comment.style.disabled, !token.style.disabled, !comment.style.secure, !token.style.secure,
              comment.style.secretField.isEmpty, token.style.secretField.isEmpty,
              !isInSecureTextField, !isHiddenOrHasHiddenAncestor,
              nativeView(for: token) == nil, directTextInputResponder(for: token) == nil,
              mountedControls.contains(where: { $0 === comment }),
              let mount = nativeView(for: comment), mount.isDescendant(of: self),
              let editor = directTextInputResponder(for: comment) as? LoomView,
              editor.isDescendant(of: mount), editor.window === window,
              !editor.isInSecureTextField, !editor.isHiddenOrHasHiddenAncestor,
              (editor.documentTextInput as? LoomTypesetEditor)?.isEditable == true else { return nil }
        for node in sequence(first: editor as LoomHostView, next: \.superview) {
            if let view = node as? LoomView, view.trust != .app { return nil }
            if node === window.root { return editor }
        }
        return nil
    }

    @_spi(LoomTools) public var pressed3576: Bool {
        guard let input = documentTextInput as? LoomTypesetEditor else { return false }
        return window?.pressedTextInput === self && input.pendingDrag?.range == input.selection
    }

    @_spi(LoomTools) public var lifting3576: Bool {
        guard let input = documentTextInput as? LoomTypesetEditor else { return false }
        return window?.pressedTextInput === self && input.draggedRange == input.selection
    }

    @_spi(LoomTools) public var released3576: Bool {
        guard let input = documentTextInput as? LoomTypesetEditor else { return false }
        return window?.isPressingText == false && input.pendingDrag == nil && input.draggedRange == nil
    }
"""

# main.swift already owns CLoomHost. Queue real GPUI events using its capture API,
# never trigger a click, submit, key, command, token change or drop handler by hand.
QUEUE = r"""
        if arguments.contains("--shot"), !arguments.contains("--press-pages") {
            TelegramStart.sharePointer3576 = { kind, point in
                loom_host_send_mouse(kind, Float(point.x), Float(point.y), false, 1)
            }
        }
"""

# StartPages waits until the real form has settled. A tick drives at most one
# stage, so the host can drain its input queue and publish its resulting state.
STEPS = r"""
    private var dragStep3576 = 0
    private var dragWait3576 = 0
    private let reverse3576 = ProcessInfo.processInfo.environment["LOOM_DRAG_DIRECTION_3576"] == "reverse"
    private var query3576: String?
    private lazy var dragFlags3576: [String: Bool] = reverse3576 ? [__REVFLAGS__] : [__FLAGS__]
    private weak var dragPage3576: LoomView?
    private weak var dragEditor3576: LoomView?
    private var dragSource3576 = CGPoint.zero

    private func dragShare3576(_ page: Shown) {
        let word = "__WORD__"
        func finish() { self.reportAndClose(page, self.dragFlags3576) }
        func ready(_ key: String, _ value: Bool) -> Bool {
            self.dragFlags3576[key] = value
            if value { return true }
            self.dragWait3576 += 1
            if self.dragWait3576 >= 40 { finish() }
            return false
        }
        func middle(_ rect: CGRect) -> CGPoint { CGPoint(x: rect.midX, y: rect.midY) }
        let forms = Self.documents(in: page.screen).filter {
            $0.window === start.window && $0.element(id: "tokenField")?.kind == .tokenField &&
                $0.element(id: "comment")?.kind == .textField
        }
        guard ready("oneForm", forms.count == 1), let form = forms.first,
              let token = form.element(id: "tokenField"), let comment = form.element(id: "comment"),
              ready("visible", form.automationVisible(token) && form.automationVisible(comment) &&
                    !form.rect(of: token).isEmpty && !form.rect(of: comment).isEmpty) else { return }
        let active = form.comment3576(comment, token: token)
        guard ready("boundEditor", active != nil), let view = active,
              let editor = view.documentTextInput as? LoomTypesetEditor else { return }
        let root = start.window.root
        let target = form.convert(middle(form.rect(of: token)), to: nil)
        let pointer = start.window.convertPoint(fromScreen: LoomPortableInput.shared.pointer)
        func insideToken(_ point: CGPoint) -> Bool {
            let local = form.convert(point, from: nil)
            return root.bounds.contains(point) && root.hitTest(point) === form &&
                form.rect(of: token).contains(local) &&
                form.deepestElement(at: local, where: { $0.kind == .tokenField }) === token
        }
        let empty = form.runtime.value(of: "tokenText")?.asString == ""
        let queryEmpty = form.runtime.value(of: "query")?.asString == ""
        let unchanged = editor.string == word && form.runtime.value(of: "comment")?.asString == word
        let isolated = form.runtime.value(of: "tokens")?.asList?.isEmpty == true
        guard let send = TelegramStart.sharePointer3576, page.path == nil, isolated else { return finish() }
        if dragStep3576 != 0 && (form !== dragPage3576 || view !== dragEditor3576) { return finish() }
__REVERSE__
        switch dragStep3576 {
        case 0:
            dragFlags3576["isolated"] = true
            guard ready("initialState", unchanged && empty && queryEmpty && insideToken(target)) else { return }
            dragPage3576 = form
            dragEditor3576 = view
            guard form.focusField(id: "comment", selectAll: true) else { return finish() }
        case 1:
            guard ready("focussed", start.window.focusedTextInput === view),
                  ready("selection", editor.selectedText == word && editor.selection.length == word.utf16.count) else { return }
            let box = editor.accessibilityRect(for: editor.selection).intersection(view.visibleRect)
            guard !box.isNull, !box.isEmpty else { return finish() }
            let source = view.convert(middle(box), to: nil)
            guard ready("sourceHit", root.bounds.contains(source) && root.hitTest(source) === view) else { return }
            dragSource3576 = source
            send(0, source)
            send(1, source)
        case 2:
            guard ready("captured", view.pressed3576 && root.hitTest(pointer) === view &&
                        editor.accessibilityRect(for: editor.selection).contains(view.convert(pointer, from: nil))) else { return }
            send(3, CGPoint(x: (dragSource3576.x + target.x) / 2, y: (dragSource3576.y + target.y) / 2))
        case 3:
            guard ready("lifted", view.lifting3576 && editor.selectedText == word) else { return }
            guard insideToken(target) else { return finish() }
            send(3, target)
        case 4:
            guard ready("heldAtTarget", view.lifting3576),
                  ready("reachedTarget", insideToken(pointer)) else { return }
            guard unchanged && empty && queryEmpty else { return finish() }
            dragFlags3576["unchangedBeforeUp"] = true
            send(2, pointer)
        default:
            guard ready("released", view.released3576) else { return }
            dragWait3576 += 1
            if dragWait3576 < 16 { return }
            dragFlags3576["sourcePreserved"] = unchanged
            dragFlags3576["noRecipients"] = isolated
            dragFlags3576["unchanged"] = empty
            dragFlags3576["queryEmpty"] = queryEmpty
            dragFlags3576["copied"] = form.runtime.value(of: "tokenText")?.asString == word
            dragFlags3576["queryUpdated"] = form.runtime.value(of: "query")?.asString == word
            return finish()
        }
        dragStep3576 += 1
        dragWait3576 = 0
    }

""".replace("__WORD__", WORD).replace("__REVERSE__", REVERSE_STEPS).replace("__REVFLAGS__", ", ".join(f'"{k}": false' for k in sorted(REVERSE_REQUIRED | REVERSE_OUTCOME))).replace("__FLAGS__", ", ".join(f'"{k}": false' for k in sorted(REQUIRED | OUTCOME)))


def replace_once(source, anchor, replacement):
    if source.count(anchor) != 1:
        raise ValueError("missing or ambiguous Debug source anchor")
    return source.replace(anchor, replacement)


def patched(pages, main, controls, renderer, sha):
    anchor = "extension TelegramStart {"
    pages = replace_once(pages, anchor, anchor + "\n    public static var sharePointer3576: ((UInt32, CGPoint) -> Void)?")
    anchor = "    private func reportAndClose(_ page: Shown, _ result: [String: Any]) {"
    pages = replace_once(pages, anchor, STEPS + anchor)
    anchor = "        let summary = Self.summary(of: page.screen)"
    pages = replace_once(pages, anchor, '        if page.id == "share.modal", dragStep3576 > 0 || dragWait3576 > 0 { return dragShare3576(page) }\n' + anchor)
    anchor = "        reportAndClose(page, (functions as [String: Any]).merging(summary) { $1 })"
    pages = replace_once(pages, anchor, '        if page.id == "share.modal" { return dragShare3576(page) }\n' + anchor)
    pages = replace_once(pages, '        report("page-shown", result)',
                         f'        report(page.id == "share.modal" ? "{MARK}{sha}" + (reverse3576 ? "-reverse" : "") : "page-shown", result)')
    anchor = '        if takeFlag("--press-pages") {'
    main = replace_once(main, anchor, QUEUE + anchor)
    anchor = "extension LoomView {"
    controls = replace_once(controls, anchor, anchor + "\n" + BINDING)
    controls = replace_once(controls, "import LoomNavigation\n", "import LoomNavigation\n" + SOURCE)
    anchor = "@_spi(LoomDesktop) import LoomUI\n"
    renderer = replace_once(renderer, anchor, anchor + WATCH)
    return pages, main, controls, renderer


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def prepare(client, action, sha, gitlink):
    loom = client / "packages/Loom"
    specs = [(client, CLIENT, PAGES), (client, CLIENT, MAIN), (loom, sha, CONTROLS), (loom, sha, EDITOR_ACCESS)]
    files, originals = [], []
    if git(client, "ls-tree", "HEAD", "packages/Loom").split()[:3] != [b"160000", b"commit", gitlink.encode()]:
        raise ValueError("unexpected client gitlink")
    for repo, pin, name in specs:
        p = repo / name
        if (p.resolve() != p or not p.is_file() or p.stat().st_nlink != 1
                or Path(git(repo, "rev-parse", "--show-toplevel").decode().strip()).resolve() != repo
                or git(repo, "rev-parse", "HEAD").decode().strip() != pin
                or git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip() != b"HEAD"):
            raise ValueError("expected the pinned, detached client and Loom in a disposable checkout")
        if git(repo, "diff", "--cached", "--name-only", "--", name):
            raise ValueError("refusing to modify a staged file")
        files.append(p)
        originals.append(git(repo, "show", "HEAD:" + name))
    modified = [s.encode() for s in patched(*(data.decode() for data in originals), sha)]
    expected, desired = (modified, originals) if action in ("restore", "run") else (originals, modified)
    if [p.read_bytes() for p in files] != expected:
        raise ValueError("unexpected working copy, refusing to overwrite or run")
    if action == "run":
        return
    if action != "restore":
        with tempfile.TemporaryDirectory() as tmp:
            for p, code in zip(files, modified):
                swift = Path(tmp) / p.name
                swift.write_bytes(code)
                subprocess.run(["swiftc", "-frontend", "-parse", "-D", "DEBUG", "-D", "LOOM_PORTABLE",
                                str(swift)], check=True)
    if action == "check":
        return
    done = []
    try:
        for p, old, new in zip(files, expected, desired):
            if p.read_bytes() != old:
                raise ValueError("working copy changed")
            p.write_bytes(new)
            done.append((p, old, new))
    except BaseException:
        for p, old, new in done:
            if p.read_bytes() == new:
                p.write_bytes(old)
        raise


def observations(log, sha, reverse=False):
    prefix = MARK + sha + ("-reverse" if reverse else "") + " "
    lines = log.splitlines()
    matches = [s for s in lines if s.startswith(MARK)]
    if len(matches) != 1 or not matches[0].startswith(prefix):
        raise ValueError("missing, duplicate or wrong-revision share-drag record")
    sequence = ["page-opens share.modal", matches[0], "page-closed share.modal", "page-end"]
    if ([s for s in lines if s.startswith(("page-opens ", MARK, "page-closed ", "page-end"))] != sequence
            or any(s.startswith(("page-refused ", "page-effect ", "page-press")) for s in lines)):
        raise ValueError("the single sample page did not finish cleanly")
    def unique(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("repeated diagnostic key")
        return fields

    flags = json.loads(matches[0][len(prefix):], object_pairs_hook=unique)
    schema = REVERSE_REQUIRED | REVERSE_OUTCOME if reverse else REQUIRED | OUTCOME
    if not isinstance(flags, dict) or flags.keys() != schema or any(type(v) is not bool for v in flags.values()):
        raise ValueError("unexpected share-drag schema")
    return flags


def run(app, sha, gitlink, expected, reverse=False):
    if not app.is_file() or app.name != "Telegram" or not os.environ.get("DISPLAY"):
        raise ValueError("expected the Debug Telegram executable and a private X display")
    with tempfile.TemporaryDirectory(prefix="share-drag-3576-") as tmp:
        home = Path(tmp)
        account, fixtures, pages = home / "profile", home / "fixtures", home / "pages.jsonl"
        account.mkdir()
        fixtures.mkdir()
        (home / "runtime").mkdir(mode=0o700)
        state = {"link": "https://example.invalid/", "linkText": LEFT + RIGHT if reverse else WORD}
        if reverse:
            state["tokenText"] = WORD
        pages.write_text(json.dumps({"id": "share.modal", "state": state}) + "\n")
        cmd = [str(app.resolve()), "--root", str(account), "--sample", str(fixtures),
               "--pages", str(pages), "--day", "--size", "1200x780", "--shot", str(home / "shot.png")]
        # One short pause per host step lets GPUI drain the queued events between
        # timer ticks. No --press-pages (it also installs placeholder services).
        cmd += ["--wait", "0.05"] * 1000
        env = {k: v for k, v in os.environ.items() if k in {
            "PATH", "DISPLAY", "XAUTHORITY", "LD_LIBRARY_PATH", "LIBGL_ALWAYS_SOFTWARE",
            "GDK_BACKEND", "XDG_SESSION_TYPE"
        }}
        env.update(TG_ISOLATED_PROFILE=home.name, LOOM_DRAG_DIRECTION_3576="reverse" if reverse else "forward",
                   LANG="C.UTF-8", HOME=str(home), XDG_CONFIG_HOME=str(home / "config"),
                   XDG_CACHE_HOME=str(home / "cache"), XDG_DATA_HOME=str(home / "data"),
                   XDG_STATE_HOME=str(home / "state"), XDG_RUNTIME_DIR=str(home / "runtime"))
        proc = subprocess.run(cmd, cwd=app.resolve().parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE, timeout=180, check=True,
                              env=env)
        flags = observations(proc.stderr.decode("utf-8", errors="replace"), sha, reverse)
        print(json.dumps({"client": CLIENT, "gitlink": gitlink, "loom": sha,
                          "direction": "token-to-comment" if reverse else "comment-to-token",
                          "expected": expected, "observations": flags}, sort_keys=True), flush=True)
        if not all(flags[k] for k in (REVERSE_REQUIRED if reverse else REQUIRED)):
            raise ValueError("the captured gesture or its prerequisites were not established")
        if reverse:
            copied = expected == "copied"
            # A pointer release can focus the original editor without inserting.
            # Observe focus on both builds and require it for a successful transfer.
            if (flags["copied"] != copied or flags["unchanged"] == copied
                    or flags["hoverAtIndex"] != copied or flags["hoverAbsent"] == copied
                    or flags["selectionAtIndex"] != copied or (copied and not flags["editorFocused"])):
                raise ValueError("unexpected comment contents, preview caret, selection or focus")
            return
        if (not flags[expected] or flags["copied"] == flags["unchanged"]
                or flags["queryEmpty"] != flags["unchanged"] or flags["queryUpdated"] != flags["copied"]):
            raise ValueError("unexpected tokenText or search query after release")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "prepare", "restore", "run"])
    parser.add_argument("client", type=Path)
    parser.add_argument("app", type=Path, nargs="?")
    parser.add_argument("--gitlink", required=True, help="client HEAD:packages/Loom gitlink")
    parser.add_argument("--loom", required=True, help="detached packages/Loom HEAD to exercise")
    parser.add_argument("--expect", choices=["unchanged", "copied"])
    parser.add_argument("--reverse", action="store_true", help="drag the tokenField text to the comment insertion point")
    args = parser.parse_args()
    if args.reverse and args.action != "run":
        parser.error("use --reverse only with run")
    if not all(re.fullmatch("[0-9a-f]{40}", s) for s in (args.loom, args.gitlink)):
        parser.error("use full lower-case revision SHAs")
    if (args.action == "run") != (args.app is not None) or (args.action == "run") != (args.expect is not None):
        parser.error("supply the executable and --expect only for run")
    try:
        prepare(args.client.resolve(), args.action, args.loom, args.gitlink)
        if args.action == "run":
            from measure_idle import private_display
            private_display()
            run(args.app, args.loom, args.gitlink, args.expect, args.reverse)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError) else type(exc).__name__
        if isinstance(exc, subprocess.CalledProcessError):
            reason += f" (exit {exc.returncode})"
        print(f"Share drag {args.action} failed: {reason}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
