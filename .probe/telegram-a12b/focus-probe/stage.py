"""Render the four Linux-only diagnostic files for the checked A or B3433 bytes."""
from hashlib import sha1
from pathlib import Path

HERE = Path(__file__).resolve().parent
if HERE.name != "focus-probe":
    HERE = HERE.parent / "host-reach-28"
CLIENT = "a12b576316b31f77e4b8670e3c0385fdd161de5f"
PKG = "packages/TelegramHost/Package.swift"
START = "packages/TelegramHost/Sources/TelegramStart/StartPages.swift"
DOC = "packages/SettingsUI/Sources/SettingsUI/Loom/settings.focusprobe.loom"
SCREEN = "Sources/LoomUI/Renderer/Screen.swift"
PINS = {
    "Sources/LoomCore/FocusTraversal.swift": ("6363cc0b236ebf77225937e002e06112b23ff492", "1a28e7a4615b175bdcd2209316e391677daf07ca"),
    "Sources/LoomCore/Runtime.swift": ("3baa900002d38bfb382c96db8cf7de3a2aa80f5f", "21395ff1bd8ccee2393cee263440e0873b4b8669"),
    "Sources/LoomUI/Renderer/DesktopStage.swift": ("7ff86ae88c35bc6decad0124848823fff633c9d3", "667dd9a8bb4b7bf66b72a2b9a4fae183cdd77e8a"),
    "Sources/LoomUI/Renderer/KeyboardFocus.swift": ("dcb85a2b2c08046b2a3cbaee0c70ab7d0fceac7d", "7c82f9d0f8d75b6f42b009432bbc91c5500eb799"),
    SCREEN: ("82e2a2ce1171783dda607655cc315f07a9c1d008", "7bc965eecd9f9b81fa85c665b7fa1f5f2e930624"),
}


ORIGINALS = {PKG: "4286359ecc877d0554193b845b84f1af81afa683", START: "03fd7343314f15be393a87ba3adb5ee416b4f229"}
DEPENDENCIES = {
    "packages/InputDataUI/Sources/InputDataUI/LoomMenuHost.swift": "30c1fc1a6491a8eb6098b0e243ea31280354e7df",
    "packages/SettingsUI/Package.swift": "7bb6185377e8c2368d93838d58faf86eb04b4558",
    "packages/LoomTelegram/Plugins/LoomScreensPlugin/plugin.swift": "57f96cf654661b696414d46e5320a1192e6f343b",
}


def insert(text, anchor, extra, before=False):
    if text.count(anchor) != 1:
        raise ValueError(f"missing or ambiguous anchor {anchor!r}")
    return text.replace(anchor, extra + anchor if before else anchor + extra)


def render(pkg, start, screen, fixed):
    pkg = insert(pkg, '        .target(name: "TelegramStart", dependencies: [\n',
                 '            .product(name: "LoomRenderer", package: "Loom", condition: .when(platforms: [.linux])),\n')
    start = insert(start, '@_spi(LoomTools) import LoomUI\n',
                   '#if os(Linux)\n@_spi(FocusProbe3433) import LoomRenderer\n#endif\n')
    hook = '        #if os(Linux)\n        if page.id == "settings.focusprobe" { return advance3433(page) }\n        #endif\n'
    start = insert(start, "        if let path = page.path {\n", hook, before=True)
    start = insert(start, "    private var shown: Shown?\n", (HERE / "Host.swift.inc").read_text(encoding="utf-8"))
    screen = insert(screen, "public final class Screen: LoomRuntimeDelegate, LoomFrameDriver {\n",
                    "    @_spi(FocusProbe3433) public private(set) var counts3433 = [0, 0, 0, 0]\n"
                    "    @_spi(FocusProbe3433) public var ring3433: Double { Double(focusRing?.frame.height ?? 0) }\n")
    screen = insert(screen, "    private func tab(back: Bool, fieldsOnly: Bool = false) {\n", "        counts3433[0] += 1\n")
    screen = insert(screen, "    public func focusControl(_ next: Element) {\n", "        counts3433[2] += 1\n")
    if fixed:
        screen = insert(screen, "    func takeKeyboard(back: Bool, after current: Element? = nil, fieldsOnly: Bool = false, releasing source: Screen? = nil) -> Bool {\n",
                        "        counts3433[1] += 1\n")
        screen = insert(screen, "        source?.releaseKeyboard()\n", "        if next.built { counts3433[3] += 1 }\n")
    fixture = (HERE / Path(DOC).name).read_text(encoding="utf-8")
    return {PKG: pkg, START: start, DOC: fixture, "packages/Loom/" + SCREEN: screen}


def overlay(source, variant):
    if variant not in ("base", "fixed") or DOC in source:
        raise ValueError("invalid focus inputs")
    fixed = variant == "fixed"
    expected = {**ORIGINALS, **{"packages/Loom/" + k: v[fixed] for k, v in PINS.items()}}
    for name, digest in expected.items():
        data = source[name]
        if sha1(b"blob %d\0" % len(data) + data).hexdigest() != digest:
            raise ValueError("focus input mismatch " + name)
    rendered = render(source[PKG].decode(), source[START].decode(), source["packages/Loom/" + SCREEN].decode(), fixed)
    return {path: content.encode() for path, content in rendered.items()}
