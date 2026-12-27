#!/usr/bin/env python3
"""Exercise 3885 in a disposable, pinned Linux Debug TelegramHost checkout."""

import argparse
import ctypes
import errno
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
BASE = "72ce832a78ddba28615602cba51a75eb59f9aa93"
LOOM = "8b1e4142494e75168c4ed4ce01cc195707738e2b"
HOST = "packages/TelegramHost/"
INPUTS = {
    HOST + "Package.swift": "4286359ecc877d0554193b845b84f1af81afa683",
    HOST + "Sources/TelegramStart/StartAccounts.swift": "031dcc226661b220eaa3bf7592acbf9415b37b28",
    HOST + "Sources/TelegramStart/StartPages.swift": "03fd7343314f15be393a87ba3adb5ee416b4f229",
}
FLAGS = {
    "peer.permissions": {"seeded", "permissionsLoaded", "mediaExpanded"},
    "peer.members": {"seeded", "memberVisible", "editEnabled", "editTagRequested", "participantLoaded", "previewUpdated",
                     "rankRequestMatched", "refusalKeptFormOpen"},
}
MARK = "sample-3885-"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def wire():
    # Minimal TL fixtures from TelegramApi/swift_scheme.tl on loom-macos-pin.
    # Keep the true parser, Postbox, categories manager and screen library in the loop.
    def u32(*words):
        return struct.pack("<" + "I" * len(words), *words)

    def text(value):
        raw = value.encode("ascii")
        return bytes([len(raw)]) + raw + bytes((-1 - len(raw)) % 4)

    def vector(*values):
        return u32(0x1CB5C415, len(values)) + b"".join(values)

    member = struct.pack("<q", 7_770_351)
    participant = u32(0x1BD54456, 1 << 2) + member + u32(1_700_000_100) + text("Lab")
    user = u32(0xB1B8CC83, 3, 0) + member + struct.pack("<q", 7770351) + text("Robin")
    channel = struct.pack("<qq", 7_770_350, 7_770_350)
    user_peer = u32(0xDDE8A54C) + member * 2
    return {
        "INPUT_CHANNEL": u32(0x77CED9D0, 0xF35AEC28) + channel,
        "LOOKUP_MEMBER": u32(0xA0AB6CC6, 0xF35AEC28) + channel + user_peer,
        "SINGLE_MEMBER": u32(0xDFB80317) + participant + vector() + vector(user),
        "EDIT_RANK": u32(0xA00F32B0, 0x27BCBBFC) + channel + user_peer + text("Helper"),
        "RECENT": u32(0xDE3F3C79), "CONTACTS": u32(0xBB6AE88D), "BANNED": u32(0x1427A5E1),
        "MEMBER_PAGE": u32(0x9AB0FEAF, 1) + vector(participant) + vector() + vector(user),
        "EMPTY_PAGE": u32(0x9AB0FEAF, 0) + vector() * 3,
    }


def once(source, needle, substitute):
    require(source.count(needle) == 1, "missing or ambiguous fixture anchor " + needle[:66])
    return source.replace(needle, substitute)


def patched(package, accounts, pages, revision):
    require(re.fullmatch("[0-9a-f]{40}", revision), "expected a full git revision")
    server = (HERE / "SampleServer.swift.inc").read_text()
    server = once(server, "__REVISION__", revision)
    for name, data in wire().items():
        server = once(server, "__" + name + "__", ", ".join(map(str, data)))
    anchor = '.target(name: "TelegramStart", dependencies: ['
    package = once(package, anchor, anchor + '\n            .product(name: "AccountTestSupport", package: "TelegramContext"),')
    accounts = once(accounts, "SystemProxyEngineFactory(RustNetworkEngineFactory(), follower: systemProxy)",
                    "ModerationSampleServer.shared")
    pages = once(pages, "import Foundation\n", "import Foundation\nimport AccountTestSupport\nimport NetworkPrimitives\n")
    anchor = "extension TelegramStart {"
    pages = once(pages, anchor, server + "\n" + anchor)
    anchor = "    private func advance() {"
    pages = once(pages, anchor, (HERE / "SamplePages.swift.inc").read_text() + "\n" + anchor)
    anchor = "        if let path = page.path {"
    pages = once(pages, anchor,
                 '        if page.id == "peer.permissions" || page.id == "peer.members" { return exerciseModerationSample(page) }\n' + anchor)
    anchor = "        let next = waiting.removeFirst()"
    pages = once(pages, anchor, anchor +
                 '\n        if next.id == "peer.permissions" || next.id == "peer.members" { return seedModerationSample(context, id: next.id) }')
    pages = once(pages, '        report("page-shown", result)',
                 '        report("' + MARK + '" + Sample.version + " " + page.id, result)')
    return [s.encode("utf-8") for s in (package, accounts, pages)]


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def prepare(client, action, revision):
    loom = client / "packages/Loom"
    require(client == client.resolve() and loom == loom.resolve(), "symlinks in checkout")
    require(Path(git(client, "rev-parse", "--show-toplevel").decode().strip()).resolve() == client,
            "use the root of a disposable checkout")
    require(git(client, "rev-parse", "HEAD").decode().strip() == revision and
            git(client, "rev-parse", "--abbrev-ref", "HEAD").strip() == b"HEAD", "expected the detached client revision")
    require(git(client, "rev-parse", "HEAD:packages/Loom").decode().strip() == LOOM
            and git(loom, "rev-parse", "HEAD").decode().strip() == LOOM, "unexpected Loom gitlink or checkout")
    require(not git(client, "diff", "--cached", "--name-only", "--", *INPUTS), "fixture sources are staged")
    if action != "restore":
        dirty = set(git(client, "diff", "HEAD", "--ignore-submodules=all", "--name-only").decode().splitlines())
        require(dirty <= set(INPUTS) and not git(loom, "diff", "HEAD", "--ignore-submodules=all", "--name-only"),
                "tracked changes outside the sample patch")
    files, before = [], []
    for name, expected in INPUTS.items():
        file = client / name
        require(file.is_file() and file.resolve() == file and file.stat().st_nlink == 1, "unsafe source path")
        require(git(client, "rev-parse", "HEAD:" + name).decode().strip() == expected, "unrecognized host source " + name)
        files.append(file)
        before.append(git(client, "show", "HEAD:" + name))
    after = patched(*(s.decode() for s in before), revision)
    old, new = (after, before) if action in ("restore", "run") else (before, after)
    require([f.read_bytes() for f in files] == old, "refusing a stale or edited working copy")
    if action == "run":
        return
    if action != "restore":
        with tempfile.TemporaryDirectory(prefix="check3885-") as tmp:
            for file, data in zip(files, after):
                copy = Path(tmp) / file.name
                copy.write_bytes(data)
                subprocess.run(["swiftc", "-frontend", "-parse", "-D", "DEBUG", "-D", "LOOM_PORTABLE", str(copy)],
                               check=True)
    if action == "check":
        return
    done = []
    try:
        for file, data, replacement in zip(files, old, new):
            require(file.read_bytes() == data, "concurrent source edit")
            file.write_bytes(replacement)
            done.append((file, data, replacement))
    except BaseException:
        for file, data, replacement in done:
            if file.read_bytes() == replacement:
                file.write_bytes(data)
        raise


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate observation key")
    return result


def trace(log):
    # Never echo arbitrary application messages, user data or serialized frames.
    labels = set.union(*FLAGS.values()) | {
        "owner", "wrong-account", "edit-attempt", "edit-matched", "edit-refused", "list",
        "rank-mismatch", "rank-duplicate", "other-mutation", "lookup-mismatch", "channel-mismatch", "other-filter",
        "lookup", "contacts", "recent", "banned", "member", "timeout", "actionError",
        "editError", "pickError", "inputError", "submitError", "unexpectedStage"
    }
    known = {"page-ready", "page-opens", "page-closed", "page-end", "page-effect", "page-press",
             "page-refused", "page-action", "sample-mutation-refused", "sample-invalid-page"}
    events = []
    for line in log.splitlines():
        if line.startswith("fixture3885-"):
            label = line.removeprefix("fixture3885-")
            if label in labels or re.fullmatch(r"wait-\d-\d{1,4}", label):
                events.append(label)
        elif line.startswith(MARK):
            events.append("observation")
        elif line.startswith(("page-", "sample-")):
            event, _, value = line.partition(" ")
            events.append((event if event in known else "unknown") + ("-" + value if value in FLAGS else ""))
        elif "OfflineAccountSeed: switched to the offline account" in line:
            events.append("offline")
    return events[:90] + (["..."] + events[-20:] if len(events) > 90 else [])


def observations(log, revision):
    events = [s for s in log.splitlines() if s.startswith(("page-", "sample-"))]
    require(len(events) == 8 and events[0].startswith("page-ready ") and events[-1] == "page-end",
            "incomplete sample, refused action or unexpected page events")
    result = {}
    for i, (name, required) in enumerate(FLAGS.items()):
        opened, line, closed = events[1 + i * 3:4 + i * 3]
        prefix = MARK + revision + " " + name + " "
        require(opened == "page-opens " + name and closed == "page-closed " + name and line.startswith(prefix),
                "wrong build, page or event order")
        flags = json.loads(line[len(prefix):], object_pairs_hook=unique)
        passed = sorted(k for k in required if type(flags) is dict and flags.get(k) is True)
        require(type(flags) is dict and flags.keys() == required and len(passed) == len(required),
                "missing evidence for " + name + " (passed steps: " + ", ".join(passed) + ")")
        result[name] = flags
    return result


def private_display():
    display = os.environ.get("DISPLAY", "")
    require(re.fullmatch(r":\d+(?:\.0)?", display), "need a local Xvfb display")
    number = display.split(".")[0].encode()
    for pid in Path("/proc").glob("[0-9]*"):
        try:
            if pid.stat().st_uid == os.getuid() and (pid / "comm").read_bytes().strip() == b"Xvfb":
                args = (pid / "cmdline").read_bytes().split(b"\0")
                if number in args[1:] and b"-nolisten" in args and b"tcp" in args:
                    return
        except OSError:
            continue
    raise ValueError("display is not a private Xvfb with TCP disabled")


def isolate():
    # Run in the child before exec. Only local unix sockets are needed for X11.
    # No shell fallback if the filter is unavailable.
    class Compare(ctypes.Structure):
        _fields_ = [("arg", ctypes.c_uint), ("op", ctypes.c_int),
                    ("a", ctypes.c_uint64), ("b", ctypes.c_uint64)]

    lib = ctypes.CDLL("libseccomp.so.2")
    ptr = ctypes.c_void_p
    lib.seccomp_init.restype = ptr
    lib.seccomp_rule_add_array.argtypes = [ptr, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint, ctypes.POINTER(Compare)]
    lib.seccomp_load.argtypes = [ptr]
    lib.seccomp_release.argtypes = [ptr]
    ctx = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    require(ctx, "cannot create network filter")
    try:
        for name in (b"socket", b"io_uring_setup"):
            number = lib.seccomp_syscall_resolve_name(name)
            compare = Compare(0, 1, socket.AF_UNIX, 0) if name == b"socket" else None  # SCMP_CMP_NE
            action = 0x00050000 | errno.EPERM
            require(number >= 0 and lib.seccomp_rule_add_array(ctx, action, number, int(compare is not None), compare) == 0,
                    "cannot install offline socket rules")
        require(lib.seccomp_load(ctx) == 0, "failed to enable network isolation")
    finally:
        lib.seccomp_release(ctx)


def run(client, revision):
    private_display()
    app = client / HOST / ".build/debug/Telegram"
    require(app.is_file() and app.resolve().is_relative_to((client / HOST / ".build").resolve()),
            "missing local Debug Telegram")
    available = set()
    for bundle in app.resolve().parent.iterdir():
        if bundle.suffix in (".bundle", ".resources"):
            for name in ("Contents/Resources/Loom/screens.json", "Loom/screens.json"):
                if (bundle / name).is_file():
                    available.update(entry["id"] for entry in json.loads((bundle / name).read_text()))
                    break
    for name in (*FLAGS, "channel.participant"):
        print(name, "in registry", name in available, flush=True)
    with tempfile.TemporaryDirectory(prefix="rights3885-") as tmp:
        home = Path(tmp)
        for name in ("profile", "fixtures", "runtime"):
            (home / name).mkdir(mode=0o700)
        pages = home / "pages.jsonl"
        pages.write_text("".join(json.dumps({"id": name}) + "\n" for name in FLAGS))
        cmd = [str(app.resolve()), "--root", str(home / "profile"), "--sample", str(home / "fixtures"),
               "--pages", str(pages), "--day", "--size", "1200x780", "--shot", str(home / "shot.png")]
        cmd += ["--wait", "0.05"] * 2400
        env = {k: v for k, v in os.environ.items() if k in {
            "PATH", "DISPLAY", "XAUTHORITY", "LD_LIBRARY_PATH", "LIBGL_ALWAYS_SOFTWARE", "GDK_BACKEND", "XDG_SESSION_TYPE"
        }}
        env.update(TG_ISOLATED_PROFILE=home.name, TG_SAMPLE_REVISION_3885=revision, LANG="C.UTF-8", HOME=str(home),
                   XDG_CONFIG_HOME=str(home / "config"), XDG_CACHE_HOME=str(home / "cache"),
                   XDG_DATA_HOME=str(home / "data"), XDG_STATE_HOME=str(home / "state"), XDG_RUNTIME_DIR=str(home / "runtime"))
        started = time.monotonic()
        try:
            proc = subprocess.run(cmd, cwd=app.resolve().parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.PIPE, env=env, preexec_fn=isolate, timeout=180)
        except subprocess.TimeoutExpired as exc:
            print("events at timeout", trace((exc.stderr or b"").decode("utf-8", errors="replace")), flush=True)
            raise
        log = proc.stderr.decode("utf-8", errors="replace")
        print("events", trace(log), "exit", proc.returncode, "seconds", round(time.monotonic() - started, 1), flush=True)
        proc.check_returncode()
        try:
            result = observations(log, revision)
        except ValueError:
            # Diagnose an extra event separately from a screen or transport failure.
            # The strict result above is still required, for both versions.
            sequence = "\n".join(line for line in log.splitlines()
                                 if line.startswith(("page-ready ", "page-opens ", MARK, "page-closed ", "page-end")))
            try:
                observations(sequence, revision)
            except ValueError:
                print("required page evidence missing or out of order")
            else:
                print("required page evidence present but unexpected events detected")
            raise
        print(json.dumps({"client": revision, "loom": LOOM, "observations": result}, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "prepare", "run", "restore"])
    parser.add_argument("client", type=Path)
    parser.add_argument("--revision", default=BASE, help="explicit detached client SHA for a changed candidate")
    args = parser.parse_args()
    try:
        client = args.client.resolve()
        prepare(client, args.action, args.revision)
        if args.action == "run":
            run(client, args.revision)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(f"Sample 3885 {args.action} failed: {reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
