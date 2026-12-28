"""One disposable Linux build tree. The default local checks never launch Swift, Cargo or Telegram."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess as sp
import sys
from time import monotonic

HERE = Path(__file__).resolve().parent
BASE = "5c222adda12d070c1db48aa6eb65b62ca1d5fc55"
CLIENT = "709465853debdf13953686a573f8898d08355b04"
IOS = "3c1574a8b61b3bdbf023c4633292e8b2f4daa09a"
FOUNDATION = "1d24f752ca119132ccc983faaf7006da2af9cde3"
BRANCH = "verify/row-focus-70946585-28"
PATCH = "88f48c318a33.diff"
DIRECT = "direct-buttons.patch"
REDIRECT = "candidate.diff"
TREE = "5b70d4df5cf9420be6d81c7b7cf961504d887e73"
FINAL = "7bc965eecd9f9b81fa85c665b7fa1f5f2e930624"
INPUTS = {
    DIRECT: "8927e75727ea9443e4c71e9eef032533af452af5635a1e12eaf769b333abe39a",
    REDIRECT: "9e58fc3608fdfa4d6993970294492e4e067693d94a70cb1fe4590b27a041b07b",
    "focus-probe/Host.swift.inc": "1a65d4f90ba68bb135f41c205b981fbe68a57a6df07805dc620b09490c18d6ea",
    "focus-probe/stage.py": "0328887556bd3cc14c2d2730ebb81aa959462ae7c6cb3bc9a7215606c6f5c681",
    "focus-probe/run.py": "d77551ec8cc64a5b94ef2a5ecc497829c535a5eb694b55003e32752e496861d6",
    "focus-probe/settings.focusprobe.loom": "fd1e11c42972ad6f1c1f9b565422db1c3388d9f6ce4832e64420a3f05f7dbef5",
    PATCH: "88f48c318a339c0cda72cc3d723cd97c72934980a4eb290943c0c6063a18316c",
    "host-probe/Host.swift.inc": "82bf4a3cc40245170214f68b856063740c4a31fad11672f111dc39137b5bbb8d",
    "host-probe/run.py": "f766e5ec35f14d1f08222b412321a1c9f3ffe7f3fb7ec78f5ef9a98813201985",
    "host-probe/stage.py": "a064946246ad0972ac04848e19d9f9bcc6a09e1f0ec6ee8a436761f336ffbede",
}
FILES = {
    "Devkit/desktop/Tests/LoomDesktopTests/RowMotionStageTests.swift": "ba476e92cd5d00284f2dd9262be878ccffb78304",
    "Sources/LoomCore/RowMotionLayers.swift": "07e989b8da0fdc808695d043532b035e2db3df8b",
    "Sources/LoomCoreAnimationCA/HostedKeyframes.swift": "b31aee805483ed053fe49de0c68466b917ef90e6",
    "Sources/LoomUI/Portable/PortableRowMotion.swift": "4f875f1cd6534849cf4331b60f70076865c29a14",
    "Sources/LoomUI/Renderer/Flights.swift": "24df92e6d2cca58afff46b75559257de251433fa",
    "Sources/LoomUI/Renderer/RowMoves.swift": "b41471771f8a93d222e1d9ea977ac22bd1e92b5e",
    "Tests/LoomUIPortableTests/RowMotionLayersTests.swift": "847c7f1c065242fc5f1f5465f2805b7021cce681",
}
FOCUS = {
    "Devkit/desktop/Tests/LoomDesktopTests/DesktopStageTests.swift": ("47eff46dd8795a6a820d661b6278368082bc26af", "80221d0ec2dd41f16e0b9497966335a080a39b6e"),
    "Devkit/desktop/Tests/LoomDesktopTests/KeyboardFocusTests.swift": ("232b86d78c58c5cfc0fc32c80dab6844b9db546e", "c649a5f4c59513c5cd6db5a1cd38e81bf97bfecc"),
    "Sources/LoomCore/FocusTraversal.swift": ("6363cc0b236ebf77225937e002e06112b23ff492", "1a28e7a4615b175bdcd2209316e391677daf07ca"),
    "Sources/LoomCore/Runtime.swift": ("3baa900002d38bfb382c96db8cf7de3a2aa80f5f", "21395ff1bd8ccee2393cee263440e0873b4b8669"),
    "Sources/LoomUI/Focus.swift": ("691e4682fa61cb297f42e985408f033da36e78cc", "f3f8a0e1b0349b722d41dc576ebf1ca642ab4303"),
    "Sources/LoomUI/Renderer/DesktopStage.swift": ("7ff86ae88c35bc6decad0124848823fff633c9d3", "667dd9a8bb4b7bf66b72a2b9a4fae183cdd77e8a"),
    "Sources/LoomUI/Renderer/KeyboardFocus.swift": ("dcb85a2b2c08046b2a3cbaee0c70ab7d0fceac7d", "7c82f9d0f8d75b6f42b009432bbc91c5500eb799"),
    "Sources/LoomUI/Renderer/Screen.swift": ("82e2a2ce1171783dda607655cc315f07a9c1d008", "6445d22a3c432b2773959cbbb639e609394fc98f"),
    "Tests/LoomTests/FocusTraversalTests.swift": ("d5291e33d3c391ff92cb87c8f6abef7d707405cc", "b3c7cdcc8293243cd7123b825f7a6f4d1f22de04"),
    "Sources/LoomUI/Mac/LoomView.swift": ("6a8e2a119ececb3c9e1dd52b2c0dd473e880136d", "c236558ad21bbb231e5796299816781f35b6bb26"),
}
MODULES = ("packages/Loom", "third-party/widget-sandbox", "third-party/twidget", "submodules/tlottie",
           "submodules/tg_owt", "submodules/tgcalls", "submodules/libprisma", "submodules/tinyasr")
NESTED = ("third-party/mtproto-engine", "third-party/td/td")
LOOM = "packages/Loom/"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def git(where, *args):
    return sp.check_output(["git", "--no-optional-locks", "-C", where, *args], text=True).strip()


def announce(name, **fields):
    print(name, json.dumps(fields, sort_keys=True), flush=True)


def inputs(local):
    selected = {}
    row = HERE.parents[1] / "row-clip-3435"
    for name, expected in INPUTS.items():
        path = HERE / name
        if local:
            if name == DIRECT:
                path = HERE.parent / "port-5c22-review-28/.probe/focus/port-5c22" / name
            elif name == REDIRECT:
                path = HERE.parent / "redirect-review-28" / name
            elif name == "focus-probe/stage.py":
                path = HERE / "focus-stage.py"
            elif name.startswith("focus-probe/"):
                path = HERE.parent / "host-reach-28" / Path(name).name
            else:
                path = row / ("patches" if name == PATCH else "") / name
        require(path.is_file() and not path.is_symlink() and sha(path) == expected, "input mismatch " + name)
        selected[name] = path
    return selected


def project(source, patch, allowed):
    """Replay checked patches in memory, with no fuzzy hunk positioning."""
    changed = {}
    blocks = patch.read_bytes().split(b"diff --git ")
    require(not blocks[0] and len(blocks) == len(allowed) + 1 and sha(patch) == INPUTS[patch.name], "unexpected patch")
    for part in blocks[1:]:
        head, body = part.split(b"\n", 1)
        index = None
        if body.startswith(b"index "):
            index, body = body.split(b"\n", 1)
        old, new, body = body.split(b"\n", 2)
        name = new[6:].decode()
        require(name in allowed and name not in changed and head == f"a/{name} b/{name}".encode()
                and old == f"--- a/{name}".encode() and new == f"+++ b/{name}".encode(), "wrong patch paths")
        raw = source[name]
        lines, result, at = raw.splitlines(keepends=True), [], 0
        for hunk in body.split(b"@@ -")[1:]:
            header, *changes = hunk.splitlines(keepends=True)
            a, n, b, m = map(int, re.fullmatch(rb"(\d+),(\d+) \+(\d+),(\d+) @@[^\n]*\n", header).groups())
            before = [s[1:] for s in changes if s[:1] in (b" ", b"-")]
            after = [s[1:] for s in changes if s[:1] in (b" ", b"+")]
            result.extend(lines[at:a - 1])
            require(a - 1 >= at and len(result) == b - 1 and len(before) == n and len(after) == m
                    and before == lines[a - 1:a - 1 + n], "bad hunk " + name)
            result.extend(after)
            at = a - 1 + n
        changed[name] = b"".join(result + lines[at:])
        require(raw != changed[name], "empty delta")
        if index is not None:
            require(index == f"index {blob(raw)}..{blob(changed[name])} 100644".encode(), "index mismatch " + name)
    require(set(changed) == set(allowed), "missing change")
    return changed


def check_tools(paths, loom):
    row, focus = [runpy.run_path(str(paths[p + "/stage.py"])) for p in ("host-probe", "focus-probe")]
    for p in ("host-probe", "focus-probe"):
        runpy.run_path(str(paths[p + "/run.py"]))["selftest"]()
    require(row["CLIENT"] == focus["CLIENT"] == CLIENT and not set(FOCUS).intersection(FILES), "different pins or overlap")
    if not loom:
        return
    require(git(loom, "rev-parse", "HEAD") == BASE and git(loom, "rev-parse", "HEAD^{tree}") == TREE, "wrong base")
    original = {}
    for name, digest in {**FILES, **{n: v[0] for n,v in FOCUS.items()}}.items():
        path = loom / name
        require(path.is_file() and not path.is_symlink(), "missing source")
        original[name] = path.read_bytes()
        require(blob(original[name]) == digest, "wrong input blob " + name)
    b35 = project(original, paths[PATCH], FILES)
    direct = project(original, paths[DIRECT], FOCUS)
    require(all(blob(direct[p]) == v[1] for p, v in FOCUS.items()), "wrong direct patch projection")
    key = focus["SCREEN"]
    b33 = {**direct, **project(direct, paths[REDIRECT], {key})}
    require(blob(b33[key]) == FINAL, "wrong redirect")
    products = {"A": original, "B3435": {**original, **b35}, "B3433": {**original, **b33}}
    for label, files in products.items():
        require(blob(files[row["MOVES"].removeprefix(LOOM)]) == row["BLOBS"]["fixed" if label == "B3435" else "base"],
                "wrong row motion projection")
        for path, pair in focus["PINS"].items():
            require(blob(files[path]) == pair[label == "B3433"], "wrong focus projection")
        announce("verified", variant=label, base=BASE, paths=len(files), changes={p: blob(b) for p,b in files.items() if original[p] != b})
    return row, focus, products


def network_jail():
    require(os.getuid() > 0 and os.getgid() > 0, "runner account required")
    return ["/usr/bin/sudo", "-n", "/usr/bin/unshare", "--net", "--", "/usr/bin/setpriv",
            "--reuid=" + str(os.getuid()), "--regid=" + str(os.getgid()), "--clear-groups", "--no-new-privs",
            "--", "/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "LANG=C.UTF-8", "/usr/bin/python3", "-I", "-B"]


def isolate_check():
    script = """import os,socket,sys
status = dict(line.split(':',1) for line in open('/proc/self/status') if ':' in line)
ok = (os.readlink('/proc/self/ns/net') != sys.argv[1] and os.getuid() == int(sys.argv[2]) > 0
      and {n for _,n in socket.if_nameindex()} == {'lo'} and int(status['NoNewPrivs']) == 1
      and int(status['CapEff'],16) == 0)
sys.exit(0 if ok else 1)
"""
    sp.run(network_jail() + ["-c", script, os.readlink("/proc/self/ns/net"), str(os.getuid())], check=True, timeout=20)
    announce("isolation", net="loopback only", elevated=False)


def modules(client):
    require(git(client, "rev-parse", "HEAD") == CLIENT, "wrong client")
    ios = client / "submodules/telegram-ios"
    require(git(ios, "rev-parse", "HEAD") == IOS, "wrong public iOS snapshot")
    versions = {}
    for root, names in [(client, MODULES), (ios, NESTED)]:
        for name in names:
            pin = git(root, "rev-parse", "HEAD:" + name)
            expected = BASE if root == client and name == "packages/Loom" else pin
            require(git(root / name, "rev-parse", "HEAD") == expected, "submodule mismatch " + name)
            versions[name] = pin
    versions["public_ios"] = IOS
    versions["tested_loom"] = BASE
    versions["generator"] = git(ios, "rev-parse", "--verify", "52a7bbfe55^")
    announce("upstream", client=CLIENT, **versions)


def monitor(name, command, client, temp, limit):
    """Keep raw build output on the ephemeral machine. Print only diagnostic categories and locations."""
    start = monotonic()
    log = temp / (name + ".log")
    announce("start", stage=name, available_gib=shutil.disk_usage(temp).free >> 30)
    with log.open("xb") as out:
        completed = sp.run(command, cwd=client, stdout=out, stderr=sp.STDOUT, timeout=limit)
    last = ""
    evidence = []
    with log.open(encoding="utf-8", errors="replace") as src:
        for line in src:
            if line.strip():
                last = line.strip()
            if completed.returncode and len(evidence) < 12:
                if match := re.search(r"([A-Za-z0-9+_.-]{1,90}\.(?:swift|rs|c|cpp|h)):(\d+):(\d+): (?:fatal )?error:", line):
                    evidence.append(list(match.groups()))
                elif match := re.search(r"no space left on device|not installed|link command failed|could not resolve host|failed to fetch|out of memory|no such module|not checked out|missing development files|signal 9", line, re.I):
                    evidence.append(match.group().lower())
    announce("end", stage=name, code=completed.returncode, seconds=round(monotonic() - start, 2),
             available_gib=shutil.disk_usage(temp).free >> 30, errors=evidence)
    require(completed.returncode == 0, "stage failed " + name)
    return last


def digest(files):
    return hashlib.sha256(json.dumps({p: hashlib.sha256(b).hexdigest() for p,b in files.items()},
                                     sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def render(originals, row, focus, products):
    prepared = {}
    for label, files in products.items():
        source = {**originals, **{LOOM + p: b for p, b in files.items()}}
        r = row["overlay"](source, "fixed" if label == "B3435" else "base")
        f = focus["overlay"](source, "fixed" if label == "B3433" else "base")
        # Independent snapshots of the two projections on the reviewed client and engine.
        require(digest(r) == ("733820a6504ac36e7f21798e8ef1c8ba4ed8c45c6b151cfbdfe20fa3d9bf2033" if label == "B3435"
                              else "e2efb22731454a86ca8253b5bd04c35d7e90b8071cf96a5324ad2ed85bd5eae5"), "row overlay changed")
        require(digest(f) == ("d6163c288f013a79fed1520cd0d6e6797a0ee51cb9b13fa94d4accaf93f4948e" if label == "B3433"
                              else "03734b3336ac95257244ae069785b577171ff7454fdbd8ef634214c069469869"), "focus overlay changed")
        require(set(r) == {*row["ORIGINALS"], row["MOVES"]} and set(f) == {*focus["ORIGINALS"], focus["DOC"],
                LOOM + focus["SCREEN"]} and set(r).isdisjoint(f), "overlay conflict")
        prepared[label] = {**source, **r, **f}
        require(len(prepared[label]) == 22, "unexpected source count")
        announce("staged", variant=label, sha256=digest(prepared[label]), engine_paths=17, client_paths=5)
    for label, allowed in [("B3435", FILES), ("B3433", FOCUS)]:
        changed = {p for p, b in prepared[label].items() if prepared["A"][p] != b}
        require(changed == {LOOM + p for p in allowed}, "source crossover " + label)
    return prepared


def prepare(client, temp, row, focus, products):
    doc = client / focus["DOC"]
    require(not doc.exists() and not doc.is_symlink() and doc.parent.is_dir(), "unexpected focus resource")
    for path, expected in focus["DEPENDENCIES"].items():
        require(blob((client / path).read_bytes()) == expected, "wrong client support file " + path)
    original = {p: (client / p).read_bytes() for p in (*row["ORIGINALS"], *focus["ORIGINALS"])}
    variants = render(original, row, focus, products)
    for variant, source in variants.items():
        parsed = []
        for name, data in source.items():
            if not name.endswith(".swift") or name in (row["PKG"], focus["PKG"]):
                continue
            path = temp / variant / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(data)
            parsed.append(path)
        monitor("parse-" + variant, ["swiftc", "-frontend", "-parse", "-D", "DEBUG", "-D", "LOOM_PORTABLE", *parsed],
                client, temp, 120)
    original.update({LOOM + p: b for p,b in products["A"].items()})
    return original, variants


def check_tree(client, expected, old):
    for name, data in expected.items():
        path = client / name
        require(not path.is_symlink() and path.resolve().is_relative_to(client) and path.read_bytes() == data,
                "source changed " + name)
    for prefix, head, roots in [
            ("", CLIENT, ["packages/ChatUI/Sources", "packages/TelegramHost/Sources", "packages/SettingsUI/Sources"]),
            (LOOM, BASE, ["Sources", "Devkit/desktop/Sources"])]:
        root = client / prefix
        require(git(root, "rev-parse", "HEAD") == head and not git(root, "diff", "--cached", "--name-only"), "index or HEAD changed")
        paths = {p for p,b in expected.items() if p.startswith(LOOM) == bool(prefix) and old.get(p) != b}
        tracked = {p.removeprefix(prefix) for p in paths if p in old}
        extra = {p.removeprefix(prefix) for p in paths if p not in old}
        require(set(git(root, "diff", "--no-renames", "--ignore-submodules=all", "--name-only", "HEAD").splitlines())
                == tracked, "unexpected tracked changes " + prefix)
        require(set(git(root, "ls-files", "--others", "--exclude-standard", "--", *roots).splitlines())
                == extra, "unexpected source files " + prefix)
        git(root, "diff", "--check", "--ignore-submodules=all", "HEAD")


def switch(client, label, current, target, original):
    check_tree(client, current, original)
    changed = []
    for name, data in target.items():
        if current.get(name) != data:
            path = client / name
            require(path.resolve().is_relative_to(client) and not path.is_symlink(), "unsafe path")
            with path.open("wb" if name in current else "xb") as out:
                out.write(data)
            changed.append(name)
    check_tree(client, target, original)
    actual = digest({p: (client / p).read_bytes() for p in target})
    require(actual == digest(target), "failed source switch")
    announce("tree", variant=label, files=len(target), changed=len(changed), sha256=actual)
    return target


def elf(path):
    require(path.is_file() and os.access(path, os.X_OK), "missing product " + path.name)
    with path.open("rb") as f:
        h = f.read(20)
    require(h[:6] == b"\x7fELF\x02\x01" and h[18:20] == b"\x3e\x00", "not an x86-64 ELF")
    return sha(path)


def resolved_gpui(app, expected, temp):
    # Query the Linux loader in the same clean environment. No application entry point is run.
    cmd = [*network_jail()[:-3], "/lib64/ld-linux-x86-64.so.2", "--list", app]
    trace = sp.run(cmd, cwd=temp, capture_output=True, text=True, timeout=25)
    paths = re.findall(r"libloom_gpui\.so\s+=>\s+(/[^\n]+?)\s+\(0x", trace.stdout)
    require(trace.returncode == 0 and len(paths) == 1 and sha(Path(paths[0])) == expected, "unresolved or different linked GPUI")


def observe(paths, namespace, mode, app, temp):
    kind = "host-probe" if namespace == "3435" else "focus-probe"
    probe = paths[kind + "/run.py"]
    suffix = ".json" if namespace == "3435" else ""
    out = temp / ("result-" + namespace + "-" + mode + suffix)
    inputs(False)
    try:
        sp.run([*network_jail(), probe, mode, app, out], cwd=temp, timeout=235 if namespace == "3435" else 355, check=True)
        if mode == "fixed":
            baseline = temp / ("result-" + namespace + "-base" + suffix)
            sp.run([*network_jail(), probe, "compare", baseline, out], cwd=temp, timeout=35, check=True)
    except (sp.CalledProcessError, sp.TimeoutExpired) as failure:
        announce("inconclusive", case=namespace, variant=mode, cause=type(failure).__name__)
        return False
    announce("observed", case=namespace, variant=mode, compared=mode == "fixed")
    return True


def run():
    deadline = monotonic() + 315 * 60
    env = os.environ
    require(sys.platform == "linux" and env.get("GITHUB_ACTIONS") == "true" and env.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and env.get("GITHUB_REPOSITORY") == "Kapuletti27/Loom" and env.get("GITHUB_EVENT_NAME") == "push"
            and env.get("GITHUB_RUN_ATTEMPT") == "1" and env.get("GITHUB_REF") == "refs/heads/" + BRANCH
            and env.get("GITHUB_ACTOR") == env.get("GITHUB_TRIGGERING_ACTOR") == "Kapuletti27", "dedicated run only")
    workspace = Path(env["GITHUB_WORKSPACE"]).resolve()
    require(HERE == workspace / "driver/.probe/row-focus-28", "unexpected controller directory")
    client = workspace / "client"
    require(client.resolve() == client, "client directory")
    temp = Path(env["RUNNER_TEMP"]).resolve() / "paired-row-focus-28"
    temp.mkdir(exist_ok=False)
    engine = temp / "engine"
    paths = inputs(False)
    isolate_check()
    modules(client)
    row, focus, products = check_tools(paths, client / LOOM)
    old, variants = prepare(client, temp, row, focus, products)
    current = old
    check_tree(client, current, old)
    require(shutil.disk_usage(client).free >= 25 * (1 << 30), "less than 25 GiB available before staging")
    monitor("stage-engine", ["python3", "-B", "tools/engine/stage.py", engine], client, temp, 1600)
    require((engine / "Package.swift").is_file() and (engine / "native/Cargo.toml").is_file(), "incomplete engine")
    builds = {}
    baseline, verified = {}, {}
    for label in ("A", "B3435", "B3433"):
        cases = ("3435", "3433") if label == "A" else (label[1:],)
        if label != "A" and not baseline[cases[0]]:
            announce("skipped", variant=label, reason="no baseline")
            continue
        if label != "A":
            require(current == variants["A"], "baseline not restored")
            require(shutil.disk_usage(client).free >= 8 * (1 << 30), "less than 8 GiB for incremental build")
            require(deadline - monotonic() >= 30 * 60, "insufficient time for incremental build")
        inputs(False)
        current = switch(client, label, current, variants[label], old)
        if label == "A":
            for name in ("ChatUI", "TelegramHost"):
                monitor("manifest-" + name, ["/usr/bin/env", "TELEGRAM_ENGINE=" + str(engine), "swift", "package",
                        "--package-path", "packages/" + name, "dump-package"], client, temp, 160)
        limit = min((180 if label == "A" else 70) * 60, int(deadline - monotonic()) - 700)
        require(limit > 0, "insufficient remaining time")
        last = monitor("build-" + label, ["python3", "-B", "-u", "packages/TelegramHost/build.py",
                        "--engine", engine, "--configuration", "debug", "--jobs", "4"], client, temp, limit)
        app = Path(last)
        require(app.name == "Telegram" and app.is_absolute() and app.resolve().is_relative_to(client / "packages/TelegramHost/.build"),
                "unexpected Telegram output")
        libs = client / LOOM / "Devkit/gpui/target/release/libloom_gpui.so"
        check_tree(client, current, old)
        product = {"elf_sha256": elf(app), "gpui_sha256": elf(libs), "info_sha256": sha(app.parent / "Info.plist")}
        resolved_gpui(app, product["gpui_sha256"], temp)
        announce("product", variant=label, **product)
        if builds:
            require(product["elf_sha256"] not in {b["elf_sha256"] for b in builds.values()}, "same ELF after Swift patch")
            require(product["gpui_sha256"] == builds["A"]["gpui_sha256"], "different GPUI")
        builds[label] = product
        for namespace in cases:
            target = baseline if label == "A" else verified
            target[namespace] = observe(paths, namespace, "base" if label == "A" else "fixed", app, temp)
            resolved_gpui(app, product["gpui_sha256"], temp)
            require(elf(app) == product["elf_sha256"] and elf(libs) == product["gpui_sha256"]
                    and sha(app.parent / "Info.plist") == product["info_sha256"], "product changed during run")
        check_tree(client, current, old)
        if label != "A":
            current = switch(client, "restored-A-after-" + label, current, variants["A"], old)
    require(verified == {"3435": True, "3433": True} and len(builds) == 3, "partial evidence only")
    announce("verified-pairs", client=CLIENT, base=BASE, model_merge=INPUTS[PATCH], focus=INPUTS[DIRECT],
             redirect=INPUTS[REDIRECT], products=builds, baseline_sha256=digest(variants["A"]))


def local(loom):
    paths = inputs(True)
    check_tools(paths, loom)
    controller = HERE / "controller.py"
    workflow = HERE / "row-focus-28.yml"
    if workflow.is_file():
        definition = workflow.read_text(encoding="utf-8")
        for p, digest in {**INPUTS, "controller.py": sha(controller)}.items():
            require(digest + "  .probe/row-focus-28/" + p in definition, "workflow pin mismatch " + p)
        for stamp in (BASE, CLIENT, IOS, FOUNDATION, BRANCH):
            require(stamp in definition, "workflow revision mismatch")
    announce("local-only", source=bool(loom), runner_started=False, controller_sha256=sha(controller))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "run"))
    parser.add_argument("--loom", type=Path)
    options = parser.parse_args()
    if options.mode == "check":
        local(options.loom)
    else:
        run()
