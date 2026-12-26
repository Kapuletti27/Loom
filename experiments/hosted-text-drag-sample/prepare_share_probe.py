"""Read-only UI discovery for #3576 in a disposable, pinned Linux checkout.

Before the normal Debug build:  python3 -B prepare_share_probe.py prepare client
Inside Xvfb after that build:    python3 -B prepare_share_probe.py run client "$SAMPLE_APP"
Afterwards (optional):          python3 -B prepare_share_probe.py restore client

'check' validates the pins and parses both patched sources without changing them.
Only the local checkout is patched. No commit, no pointer events, no account.
The result is a set of observations, never a drag-and-drop test result.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

CLIENT = "0fcedc252eceaaa20c7586ba0ec3d172f3d1b42c"
LOOM = "3a3404d17fe4edf706da18a01c4537fdc6296fa9"
PAGES = "packages/TelegramHost/Sources/TelegramStart/StartPages.swift"
CONTROLS = "Sources/LoomUI/Portable/PortableNativeControls.swift"
MARK = "share-probe-3576"
KEYS = frozenset("""
uniqueForm tokenField tokenVisible tokenUnhosted tokenHit tokenEnabled
textField richComment commentVisible commentEnabled commentMounted nativeHost
uniqueEditor nestedEditor directResponder sameWindow editorEditable editorHit
formTrusted editorTrusted nonSecret sameNearestDocument
""".split())

# Keep slot access in the same module as the internal responder lookup.
# The extra SPI exposes only booleans. There are no focus, input or update calls.
BINDING = r"""
    @_spi(LoomTools) public func inspectShare3576(_ token: Element, _ comment: Element,
                                                 root: LoomHostView) -> [String: Bool] {
        var flags: [String: Bool] = [:]
        func trusted(_ view: LoomView) -> Bool {
            for holder in sequence(first: view as LoomHostView, next: \.superview) {
                if let node = holder as? LoomView, node.trust != .app { return false }
                if holder === root { return true }
            }
            return false
        }
        func document(_ view: LoomView) -> LoomHostView? {
            sequence(first: view as LoomHostView, next: \.superview).dropFirst().first { $0 is LoomView }
        }
        func hit(_ element: Element) -> LoomHostView? {
            let frame = self.rect(of: element)
            guard !frame.isEmpty else { return nil }
            let point = self.convert(CGPoint(x: frame.midX, y: frame.midY), to: nil)
            return root.bounds.contains(point) ? root.hitTest(point) : nil
        }
        func inputs(_ node: LoomHostView) -> [LoomView] {
            if let view = node as? LoomView, view.documentTextInput != nil { return [view] }
            return node.subviews.flatMap(inputs)
        }
        flags["formTrusted"] = trusted(self)
        flags["tokenEnabled"] = !token.style.disabled
        flags["tokenUnhosted"] = nativeView(for: token) == nil && directTextInputResponder(for: token) == nil
        flags["tokenHit"] = hit(token) === self
        flags["commentEnabled"] = !comment.style.disabled
        if case .record = comment.style.rich { flags["richComment"] = true }
        flags["commentMounted"] = mountedControls.contains { $0 === comment }
        guard let mount = nativeView(for: comment) else { return flags }
        flags["nativeHost"] = true
        let editors = inputs(mount)
        guard editors.count == 1, let editor = editors.first else { return flags }
        flags["uniqueEditor"] = true
        flags["nestedEditor"] = editor !== mount && editor.isDescendant(of: mount) && mount.isDescendant(of: self)
        flags["directResponder"] = (directTextInputResponder(for: comment) as? LoomView) === editor
        flags["sameWindow"] = window != nil && editor.window === window
        flags["editorEditable"] = (editor.documentTextInput as? LoomTypesetEditor)?.isEditable == true
        flags["editorHit"] = hit(comment) === editor
        flags["editorTrusted"] = trusted(editor)
        flags["nonSecret"] = !isInSecureTextField && !editor.isInSecureTextField &&
            !token.style.secure && token.style.secretField.isEmpty &&
            !comment.style.secure && comment.style.secretField.isEmpty
        flags["sameNearestDocument"] = document(self) === document(editor)
        return flags
    }
"""

# Compute metadata only after stock StartPages has allowed layout to settle.
# A missing or ambiguous form yields a negative record, not a false positive.
PROBE = """
    private func inspectShare3576(_ page: Shown) {
        var flags: [String: Bool] = [__FLAGS__]
        defer { report("share-probe-3576", flags) }
        var forms: [(LoomView, Element, Element)] = []
        for view in Self.documents(in: page.screen) where view.window != nil {
            let token = view.element(id: "tokenField")
            let comment = view.element(id: "comment")
            if token?.kind == .tokenField { flags["tokenField"] = true }
            if comment?.kind == .textField { flags["textField"] = true }
            if let token, token.kind == .tokenField, let comment, comment.kind == .textField {
                forms.append((view, token, comment))
            }
        }
        guard forms.count == 1, let (view, token, comment) = forms.first else { return }
        flags["uniqueForm"] = true
        flags["tokenVisible"] = view.automationVisible(token) && !view.rect(of: token).isEmpty
        flags["commentVisible"] = view.automationVisible(comment) && !view.rect(of: comment).isEmpty
        for (key, value) in view.inspectShare3576(token, comment, root: start.window.root) {
            flags[key] = value
        }
    }

""".replace("__FLAGS__", ", ".join(f'"{k}": false' for k in sorted(KEYS)))


def replace_once(source, anchor, replacement):
    if source.count(anchor) != 1:
        raise ValueError("pinned Swift anchor missing or ambiguous")
    return source.replace(anchor, replacement)


def patched(pages, controls):
    anchor = "    private func reportAndClose(_ page: Shown, _ result: [String: Any]) {"
    pages = replace_once(pages, anchor, PROBE + anchor)
    pages = replace_once(pages, '        report("page-shown", result)',
                         '        if page.id == "share.modal" { inspectShare3576(page) }\n'
                         '        else { report("page-shown", result) }')
    anchor = "extension LoomView {"
    controls = replace_once(controls, anchor, anchor + "\n" + BINDING)
    return pages, controls


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def prepare(client, action):
    loom = client / "packages/Loom"
    specs = [(client, CLIENT, PAGES), (loom, LOOM, CONTROLS)]
    files, originals = [], []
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
    if git(client, "ls-tree", "HEAD", "packages/Loom").split()[:3] != [b"160000", b"commit", LOOM.encode()]:
        raise ValueError("unexpected Loom gitlink")
    modified = [s.encode() for s in patched(*(data.decode() for data in originals))]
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


def observations(log):
    prefix = MARK + " "
    lines = log.splitlines()
    matches = [s[len(prefix):] for s in lines if s.startswith(prefix)]
    if len(matches) != 1 or lines.count("page-end") != 1 or "page-refused share.modal" in lines:
        raise ValueError("sample did not finish one share discovery")
    flags = json.loads(matches[0])
    if not isinstance(flags, dict) or flags.keys() != KEYS or any(type(v) is not bool for v in flags.values()):
        raise ValueError("unexpected probe schema")
    return flags


def run(app):
    if not app.is_file() or app.name != "Telegram" or not os.environ.get("DISPLAY"):
        raise ValueError("expected the Debug Telegram executable and a private X display")
    with tempfile.TemporaryDirectory(prefix="share-3576-") as tmp:
        home = Path(tmp)
        account, fixtures, pages = home / "profile", home / "fixtures", home / "pages.jsonl"
        account.mkdir()
        fixtures.mkdir()
        pages.write_text(json.dumps({"id": "share.modal", "state": {
            "link": "https://example.invalid/", "linkText": "loomeditortoken"}}) + "\n")
        proc = subprocess.run([str(app.resolve()), "--root", str(account), "--sample", str(fixtures),
                               "--pages", str(pages), "--day", "--size", "1200x780"],
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                              timeout=150, check=True)
        flags = observations(proc.stderr.decode("utf-8", errors="replace"))
        print(json.dumps(flags, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "prepare", "restore", "run"])
    parser.add_argument("client", type=Path)
    parser.add_argument("app", type=Path, nargs="?")
    args = parser.parse_args()
    if (args.action == "run") != (args.app is not None):
        parser.error("supply the executable only for run")
    try:
        prepare(args.client.resolve(), args.action)
        if args.action == "run":
            run(args.app)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError) else type(exc).__name__
        if isinstance(exc, subprocess.CalledProcessError):
            reason += f" (exit {exc.returncode})"
        print(f"Share probe {args.action} failed: {reason}. No result.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
