"""Generate isolated Debug sample overlays. This script never edits a checkout."""
import argparse
import json
from pathlib import Path

from fixture_3437 import git_blob, patch_document, row

HERE = Path(__file__).resolve().parent
RENDERER = "Sources/LoomUI/Renderer/Access.swift"
PAGES = "packages/TelegramHost/Sources/TelegramStart/StartPages.swift"
PACKAGE = "packages/TelegramHost/Package.swift"
DOCUMENT = "packages/DataUsageUI/Sources/DataUsageUI/Loom/storage.usage.loom"
PIN = {
    PAGES: "03fd7343314f15be393a87ba3adb5ee416b4f229",
    PACKAGE: "4286359ecc877d0554193b845b84f1af81afa683",
}
ENGINE_BLOBS = {
    "base": "b09e3ff9c4945359fe93d314a4a0211bee3118ae",
    "fixed": "cfd1c89177d406f2691362b7b925da091e749157",
}


def once(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise ValueError(f"changed or ambiguous anchor: {anchor.strip()}")
    return text.replace(anchor, replacement, 1)


def pinned(data, expected):
    if git_blob(data) != expected:
        raise ValueError("input does not match pinned source")
    return data.decode("utf-8")


def overlays(variant, package, pages, document, access):
    package = pinned(package, PIN[PACKAGE])
    pages = pinned(pages, PIN[PAGES])
    access = pinned(access, ENGINE_BLOBS[variant])
    document = patch_document(document)

    start_target = '        .target(name: "TelegramStart", dependencies: [\n'
    renderer = '            .product(name: "LoomRenderer", package: "Loom", condition: .when(platforms: [.linux])),\n'
    package = once(package, start_target, start_target + renderer)
    import_ui = '@_spi(LoomTools) import LoomUI\n'
    imports = '#if os(Linux)\n@_spi(Loom3437Probe) import LoomRenderer\n#endif\n'
    pages = once(pages, import_ui, import_ui + imports)
    member = '    private var shown: Shown?\n'
    state = """    #if os(Linux)
    private typealias Segment3437Result = ([String: Any], () -> String?)
    private var segment3437Pending: (() -> Segment3437Result?)?
    private var segment3437Control: Segment3437Result?
    private var segment3437AskedForFrame = false
    #endif
"""
    pages = once(pages, member, member + state)
    path = "        if let path = page.path {\n"
    hook = """        #if os(Linux)
        if page.id == "storage.usage" {
            guard page.calm >= Self.calmSteps || page.steps >= Self.mostSteps else { return }
            return advanceSegment3437(page)
        }
        #endif
"""
    pages = once(pages, path, hook + path)
    closing = "    private func reportAndClose(_ page: Shown, _ result: [String: Any]) {"
    pages = once(pages, closing, (HERE / "StartProbe.swift.inc").read_text() + closing)
    data = json.dumps(row(False)["state"]["data"], ensure_ascii=False, separators=(",", ":"))
    probe = (HERE / "Probe.swift.inc").read_text()
    access += once(probe, "__DATA_AFTER__", data)
    return {
        PACKAGE: package.encode(), PAGES: pages.encode(), DOCUMENT: document,
        "packages/Loom/" + RENDERER: access.encode(),
        "pages.jsonl": (json.dumps(row(True)) + "\n").encode(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=tuple(ENGINE_BLOBS))
    parser.add_argument("client", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    c = args.client
    files = overlays(args.variant, (c / PACKAGE).read_bytes(), (c / PAGES).read_bytes(),
                     (c / DOCUMENT).read_bytes(), (c / "packages/Loom" / RENDERER).read_bytes())
    args.output.mkdir(exist_ok=False)
    for name, contents in files.items():
        dest = args.output / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(contents)


if __name__ == "__main__":
    main()
