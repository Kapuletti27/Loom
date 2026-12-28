"""Prepare diagnostic copies only. Apply to a disposable Debug client before building."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
CLIENT = "a12b576316b31f77e4b8670e3c0385fdd161de5f"
PKG = "packages/ChatUI/Package.swift"
HOST = "packages/ChatUI/Sources/ChatUI/ChatLoomHistoryListHost.swift"
MOVES = "packages/Loom/Sources/LoomUI/Renderer/RowMoves.swift"
ORIGINALS = {PKG: "22b458538bffbae26219795eddd17db382ffdf7f", HOST: "7ac76cee463144296e65568760fac0a4ed44e0c2"}
BLOBS = {"base": "b41471771f8a93d222e1d9ea977ac22bd1e92b5e", "fixed": "89a663e3e0dd08681388ae63788819d8fef2d2b7"}


def once(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise ValueError("missing or ambiguous diagnostic anchor")
    return text.replace(anchor, replacement, 1)


def overlay(originals, variant):
    src = {}
    for path, pin in {**ORIGINALS, MOVES: BLOBS[variant]}.items():
        data = originals[path]
        if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != pin:
            raise ValueError("unreviewed blob: " + path)
        src[path] = data.decode("utf-8")
    target = '            name: "ChatUI",\n            dependencies: [\n'
    src[PKG] = once(src[PKG], target, target + '                .product(name: "LoomRenderer", package: "Loom", condition: .when(platforms: [.linux])),\n')
    host = "#if os(Linux) && DEBUG\nimport ChatCore\nimport Postbox\n@_spi(Clip3435) import LoomRenderer\n#endif\n" + src[HOST]
    member = '    private let motion = LoomRowMotion(policy: .chatHistory)\n'
    host = once(host, member, member + (HERE / "Host.swift.inc").read_text(encoding="utf-8") + "\n")
    arm = '        model.surface = self\n'
    host = once(host, arm, arm + "        #if os(Linux) && DEBUG\n        install3435()\n        #endif\n")
    begin = "        motion.begin(view: list.loomView, removing: removing, reshaping: reshaping, rows: { rows(items, in: range) })"
    end = "        self.motion.end(motion, view: list.loomView, rows: { rows(items, in: range) })"
    host = once(host, begin, """        #if os(Linux) && DEBUG
        if let id = key3435, phase3435 == 0 {
            guard removing.count == 1, removing.contains(id), let row = rows(items, in: range)[id],
                  ObjectIdentifier(row) == element3435 else { stop3435("wrong-removal") }
            phase3435 = 1
        }
        #endif
""" + begin)
    src[HOST] = once(host, end, """        #if os(Linux) && DEBUG
        if let id = key3435, phase3435 == 1 {
            guard motion.fadeOut.contains(id), !items.contains(where: { $0.stableId == id })
                else { stop3435("no-fade") }
            phase3435 = 2
        }
        #endif
""" + end)

    moves = once(src[MOVES], "final class RowMoves {\n", """final class RowMoves {
    fileprivate var tracked3435: AnyHashable?
    fileprivate var sample3435: [Double]?
    fileprivate var picture3435: ObjectIdentifier?
""")
    extension = "extension Screen {\n"
    moves = once(moves, extension, extension + """    @_spi(Clip3435) public func watch3435(_ key: AnyHashable) {
        painter.rowMoves.tracked3435 = key
        painter.rowMoves.sample3435 = nil
        painter.rowMoves.picture3435 = nil
    }

    @_spi(Clip3435) public var departed3435: [Double]? {
        let moves = painter.rowMoves
        guard let key = moves.tracked3435, moves.ghostOpacity(for: key, at: clock.now) == nil else { return nil }
        return moves.sample3435
    }

""")
    fade = "        painter.rowMoves.add(picture, as: id, in: frame, duration: duration, at: clock.now)"
    moves = once(moves, fade, fade + """
        if painter.rowMoves.tracked3435 == id { painter.rowMoves.picture3435 = ObjectIdentifier(picture) }""")
    # Record the original 'picture:' argument actually passed to Canvas, without deriving it from expected values.
    destination = "ghost.frame" if variant == "base" else "visible"
    lines = [line for line in moves.splitlines() if ".image(ghost.picture.id, " + destination + ", picture: " in line]
    if len(lines) != 1:
        raise ValueError("ambiguous ghost draw")
    draw = lines[0]
    value = draw.split("picture: ", 1)[1].split(",", 1)[0]
    if value != ("ghost.frame" if variant == "base" else "picture"):
        raise ValueError("unknown source geometry")
    measured = once(draw, "_ = canvas.", "let drawn3435 = canvas.")
    moves = once(moves, draw, measured + """
            if drawn3435, sample3435 == nil, host == nil, let id = tracked3435,
               picture3435 == ObjectIdentifier(ghost.picture), ghosts[id]?.picture === ghost.picture {
                let alpha = canvas.alpha * ghost.opacity(at: time)
                if alpha > 0, alpha <= 1, ghost.frame.width > 0, ghost.frame.height > 0 {
                    sample3435 = [Double(""" + destination + """.height), Double(""" + value + """.height), alpha]
                }
            }""")
    src[MOVES] = moves
    return {path: text.encode("utf-8") for path, text in src.items()}


def stage(variant, client, out):
    client, out = client.resolve(strict=True), out.resolve()
    if out.is_relative_to(client) or out.exists():
        raise ValueError("need a new staging directory outside the checkout")
    def head(directory):
        return subprocess.check_output(["git", "--no-optional-locks", "-C", directory, "rev-parse", "HEAD"], text=True).strip()
    if head(client) != CLIENT:
        raise ValueError("wrong Telegram commit")
    loom = head(client / "packages/Loom")
    files = overlay({path: (client / path).read_bytes() for path in [*ORIGINALS, MOVES]}, variant)
    out.mkdir()
    sha = {}
    for name, data in files.items():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(data)
        sha[name] = hashlib.sha256(data).hexdigest()
    print(json.dumps({"client": CLIENT, "loom_head": loom, "variant": variant, "source_blob": BLOBS[variant], "sha256": sha}, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=BLOBS)
    parser.add_argument("client", type=Path)
    parser.add_argument("out", type=Path)
    stage(**vars(parser.parse_args()))
