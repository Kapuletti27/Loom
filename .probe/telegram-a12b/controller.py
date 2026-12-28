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
CLIENT = "a12b576316b31f77e4b8670e3c0385fdd161de5f"
IOS = "d97259c9d03100d284a1a1fe1da3428795872cfc"
FOUNDATION = "1d24f752ca119132ccc983faaf7006da2af9cde3"
BRANCH = "verify/telegram-a12b5763-rows-focus-caret-28"
TREE = "5b70d4df5cf9420be6d81c7b7cf961504d887e73"
PIN = "8b1e4142494e75168c4ed4ce01cc195707738e2b"
INPUTS = {
    "3428.diff": "9ed638ae2e84f70e7ee43ee93e0742b57b671dca7c982b4b439596b2320e829b",
    "3433.diff": "1c92602d6d3f323ff3940df3d9ebc541d7c4408cf08ad8ea0563eac09d9fd2e4",
    "3435.diff": "f5e9e5f1ab61fc1be1ddbf8528d1e4d97599b74568c33703031cbe2d14d4b674",
    "caret-probe/Chat.swift.inc": "7d9329661732765cfe6b7a296357f567305b477985313a53721fb050a3d8e566",
    "caret-probe/run.py": "347d9600b24f78ed2cc8b2293a0990d690772d0a537b0c52a07d1f23005e71ea",
    "caret-probe/stage.py": "6939c3c1458d20b2dfa0454a7c98587a9db80b39231e376899a943835fb59e07",
    "changes.json": "ef294143ffa71df2d25c3aa0fc409d181f456b7fe6f2db1f30fd223d735ddee3",
    "focus-probe/Host.swift.inc": "1a65d4f90ba68bb135f41c205b981fbe68a57a6df07805dc620b09490c18d6ea",
    "focus-probe/run.py": "d77551ec8cc64a5b94ef2a5ecc497829c535a5eb694b55003e32752e496861d6",
    "focus-probe/settings.focusprobe.loom": "fd1e11c42972ad6f1c1f9b565422db1c3388d9f6ce4832e64420a3f05f7dbef5",
    "focus-probe/stage.py": "cbc49d8749dc0c4908d5d8de07a16c9d4b5dea3c5ae12ed48d702ac3f76b6405",
    "host-probe/Host.swift.inc": "82bf4a3cc40245170214f68b856063740c4a31fad11672f111dc39137b5bbb8d",
    "host-probe/run.py": "f766e5ec35f14d1f08222b412321a1c9f3ffe7f3fb7ec78f5ef9a98813201985",
    "host-probe/stage.py": "d7863ce7f2128bfe7d1c16d65a565e1cfe54b3d26953223eca0d9ab8da2509df",
    "projected.json": "f0c1ec54cc315ed346a744a256307512f41a54692d492f3d0f0b582bd7b331ef"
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


def digest(files):
    return hashlib.sha256(json.dumps({p: hashlib.sha256(b).hexdigest() for p,b in files.items()},
                                     sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def check_tree(client, expected, old):
    for name, data in expected.items():
        path = client / name
        require(not path.is_symlink() and path.resolve().is_relative_to(client) and path.read_bytes() == data,
                "source changed " + name)
    for prefix, head, roots in [
            ("", CLIENT, ["packages/ChatUI/Sources", "packages/TelegramHost/Sources", "packages/SettingsUI/Sources", "packages/ChatInputPanel/Sources"]),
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
    paths = re.findall(r"(?m)^\s*(?:libloom_gpui\.so\s+=>\s+)?(/[^\n]+?/libloom_gpui\.so)\s+\(0x", trace.stdout)
    announce("loader", code=trace.returncode, resolved=len(paths), missing=trace.stdout.count("not found"))
    require(trace.returncode == 0 and len(paths) == 1 and sha(Path(paths[0])) == expected, "unresolved or different linked GPUI")


PROBES = {"3435": "host-probe", "3433": "focus-probe", "3428": "caret-probe"}


def inputs():
    paths = {}
    for name, expected in INPUTS.items():
        path = HERE / name
        require(path.is_file() and path.resolve() == path and path.is_relative_to(HERE)
                and sha(path) == expected, "modified driver " + name)
        paths[name] = path
    return paths


def capture_inputs(paths, client, loom):
    require(git(loom, "rev-parse", "HEAD") == BASE and git(loom, "rev-parse", "HEAD^{tree}") == TREE, "unexpected engine")
    require(not git(loom, "status", "--porcelain", "--untracked-files=all"), "dirty engine")
    probes = {}
    for key, subdir in PROBES.items():
        probes[key] = runpy.run_path(str(paths[subdir + "/stage.py"]))
        require(probes[key]["CLIENT"] == CLIENT, "probe client mismatch")
        runpy.run_path(str(paths[subdir + "/run.py"]))["selftest"]()
    row, focus, editor = (probes[k] for k in PROBES)
    require(editor["PIN"] == PIN and editor["BASE"] == BASE and editor["PATCH"] == INPUTS["3428.diff"], "caret pins")
    changes = json.loads(paths["changes.json"].read_bytes())
    require(set(changes) == set(PROBES) and [len(changes[n]) for n in PROBES] == [7, 10, 3], "three products")
    originals = {}
    for key in PROBES:
        for path, sides in changes[key].items():
            p = loom / path
            require(p.is_file() and p.resolve() == p and p.is_relative_to(loom)
                    and path not in originals and path.endswith(".swift"), "overlap or invalid source")
            originals[path] = p.read_bytes()
            require(blob(originals[path]) == sides[0], "wrong input " + path)
    variants = {"A": originals}
    for key in PROBES:
        own = project(originals, paths[key + ".diff"], changes[key])
        for name, content in own.items():
            require(blob(content) == changes[key][name][1], "incorrect product " + name)
        variants["B" + key] = {**originals, **own}
    require(all(focus["PINS"][name] == tuple(changes["3433"][name]) for name in focus["PINS"]), "renderer pins")
    doc = client / focus["DOC"]
    require(doc.parent.is_dir() and not doc.exists() and not doc.is_symlink(), "new documentation fixture")
    fixed = {}
    for probe in probes.values():
        for name, expected in probe["ORIGINALS"].items():
            p = (loom / name.removeprefix(LOOM)) if name.startswith(LOOM) else (client / name)
            require(p.resolve() == p and name not in fixed, "shared fixture alias")
            fixed[name] = p.read_bytes()
            require(blob(fixed[name]) == expected, "unexpected support file " + name)
    require(len(fixed) == 6 and not any(LOOM + n in fixed for n in originals), "input count")
    base = {**fixed, **{LOOM + n:b for n,b in originals.items()}}
    prepared = {}
    for label, product in variants.items():
        candidate = {**fixed, **{LOOM + n:b for n,b in product.items()}}
        before = digest(candidate)
        additions = {}
        for key in PROBES:
            variant = "fixed" if label == "B" + key else "base"
            overlay = probes[key]["overlay"](candidate, variant)
            require(not set(additions).intersection(overlay), "shared overlay file")
            additions.update(overlay)
        require(before == digest(candidate), "unexpected mutation")
        require(set(additions) == set(fixed) | {row["MOVES"], LOOM + focus["SCREEN"], focus["DOC"]}, "probe scope")
        prepared[label] = {**candidate, **additions}
        require(len(prepared[label]) == 27 and set(prepared[label]) == set(base) | {focus["DOC"]}, label)
        if label != "A":
            delta = {p for p,v in prepared[label].items() if prepared["A"][p] != v}
            require(delta == {LOOM + n for n in changes[label[1:]]}, "cross-contamination " + label)
        announce("projected", variant=label, sha256=digest(prepared[label]), files=len(prepared[label]))
    return base, prepared, probes


def attest(paths, client, loom):
    base, prepared, probes = capture_inputs(paths, client, loom)
    expected = json.loads(paths["projected.json"].read_bytes())
    require({k:digest(v) for k,v in prepared.items()} == expected, "diagnostic projection differs")
    return base, prepared, probes


def diagnostic(line):
    line = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
    if not line or re.search(r"password|secret|auth[=:]|bearer |x-access-token|token=|credential|authorization|key[=:]", line, re.I):
        return ""
    line = re.sub(r"https?://[^ ]+", "[url]", line)
    line = line.replace(os.environ.get("GITHUB_WORKSPACE", "/home/runner/work/Loom/Loom"), "$workspace")
    line = line.replace(os.environ.get("RUNNER_TEMP", "/home/runner/work/_temp"), "$temp")
    return line[:320]


def monitor(name, command, client, temp, limit):
    start = monotonic()
    log = temp / (name + ".log")
    announce("start", stage=name, available_gib=shutil.disk_usage(temp).free >> 30)
    code = -1
    with log.open("xb") as out:
        with sp.Popen(command, cwd=client, stdin=sp.DEVNULL, stdout=out, stderr=sp.STDOUT, start_new_session=True) as proc:
            while proc.poll() is None:
                remaining = start + limit - monotonic()
                if remaining <= 0:
                    import signal
                    os.killpg(proc.pid, signal.SIGTERM)
                    try:
                        proc.wait(timeout=12)
                    except sp.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
                    break
                try:
                    code = proc.wait(timeout=min(remaining, 180))
                except sp.TimeoutExpired:
                    announce("progress", stage=name, seconds=round(monotonic()-start),
                             log_bytes=log.stat().st_size, available_gib=shutil.disk_usage(temp).free >> 30)
            if proc.returncode is not None:
                code = proc.returncode
    from collections import deque
    tail = deque(maxlen=22)
    evidence = []
    last = ""
    with log.open(encoding="utf-8", errors="replace") as src:
        for line in src:
            if line.strip():
                last = line.strip()
            if code:
                value = diagnostic(line)
                if not value:
                    continue
                tail.append(value)
                if len(evidence) < 22 and re.search(r"error[:\[]|failed to|not found|not installed|no such|missing|Caused by:|exit status|failed command|command .* returned|Cannot |fatal:|\.swift:\d+:\d+: (?:fatal )?error", value, re.I):
                    evidence.append(value)
    announce("end", stage=name, code=code, seconds=round(monotonic() - start, 2), sha256=sha(log),
             available_gib=shutil.disk_usage(temp).free >> 30, evidence=evidence, last_lines=list(tail) if code else [])
    require(code == 0, "stage failed " + name)
    return last


def observe(paths, key, mode, app, temp):
    probe = paths[PROBES[key] + "/run.py"]
    suffix = "" if key == "3433" else ".json"
    out = temp / ("result-" + key + "-" + mode + suffix)
    inputs()
    try:
        sp.run([*network_jail(), probe, mode, app, out], cwd=temp, timeout={"3435":245,"3433":370,"3428":435}[key], check=True)
        if mode == "fixed":
            baseline = temp / ("result-" + key + "-base" + suffix)
            sp.run([*network_jail(), probe, "compare", baseline, out], cwd=temp, timeout=45, check=True)
    except (sp.CalledProcessError, sp.TimeoutExpired) as failure:
        announce("inconclusive", case=key, variant=mode, error=type(failure).__name__)
        return False
    announce("observed", case=key, variant=mode, compared=mode == "fixed")
    return True


def run():
    deadline = monotonic() + 322 * 60
    env = os.environ
    require(not env.get("LOOM_ANDROID_HOST"), "unexpected Android host")
    require(sys.platform == "linux" and env.get("GITHUB_ACTIONS") == "true" and env.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and env.get("GITHUB_REPOSITORY") == "Kapuletti27/Loom" and env.get("GITHUB_EVENT_NAME") == "push"
            and env.get("GITHUB_RUN_ATTEMPT") == "1" and env.get("GITHUB_REF") == "refs/heads/" + BRANCH
            and env.get("GITHUB_ACTOR") == env.get("GITHUB_TRIGGERING_ACTOR") == "Kapuletti27", "dedicated run only")
    workspace = Path(env["GITHUB_WORKSPACE"]).resolve()
    require(HERE == workspace / "driver/.probe/telegram-a12b", "unexpected controller")
    client = workspace / "client"
    require(client.resolve() == client, "client directory")
    temp = Path(env["RUNNER_TEMP"]).resolve() / "acceptance-a12b"
    temp.mkdir(exist_ok=False)
    engine = temp / "engine"
    paths = inputs()
    isolate_check()
    modules(client)
    require(git(client, "rev-parse", "HEAD:packages/Loom") == PIN, "original engine pin")
    require(not (client / "rust/window/Cargo.toml").exists(), "incompatible native crate dependency")
    old, variants, probes = attest(paths, client, client / LOOM)
    for probe in probes.values():
        for name, expected in probe.get("DEPENDENCIES", {}).items():
            require(blob((client / name).read_bytes()) == expected, "wrong linked source " + name)
    for variant, source in variants.items():
        parsed = []
        for name, data in source.items():
            if not name.endswith(".swift") or name.endswith("/Package.swift"):
                continue
            path = temp / variant / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(data)
            parsed.append(path)
        monitor("parse-" + variant, ["swiftc", "-frontend", "-parse", "-D", "DEBUG", "-D", "LOOM_PORTABLE", *parsed],
                client, temp, 120)
    current = old
    check_tree(client, current, old)
    require(shutil.disk_usage(client).free >= 25 * (1 << 30), "less than 25 GiB before staging")
    monitor("stage-engine", ["python3", "-B", "tools/engine/stage.py", engine], client, temp, 1600)
    require((engine / "Package.swift").is_file() and (engine / "native/Cargo.toml").is_file(), "incomplete engine")
    builds, baseline, verified = {}, {}, {}
    for label in ("A", "B3435", "B3433", "B3428"):
        cases = tuple(PROBES) if label == "A" else (label[1:],)
        if label != "A" and not baseline[cases[0]]:
            announce("skipped", variant=label, reason="missing or invalid matching baseline")
            continue
        if label != "A":
            require(current == variants["A"], "baseline not restored")
            require(shutil.disk_usage(client).free >= 8 * (1 << 30), "less than 8 GiB for incremental build")
            require(deadline - monotonic() >= 30 * 60, "insufficient time for incremental build")
        inputs()
        current = switch(client, label, current, variants[label], old)
        if label == "A":
            for name in ("ChatUI", "TelegramHost"):
                monitor("manifest-" + name, ["/usr/bin/env", "TELEGRAM_ENGINE=" + str(engine), "swift", "package",
                        "--package-path", "packages/" + name, "dump-package"], client, temp, 160)
        limit = min((180 if label == "A" else 70) * 60, int(deadline - monotonic()) - 630)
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
        for key in cases:
            target = baseline if label == "A" else verified
            target[key] = observe(paths, key, "base" if label == "A" else "fixed", app, temp)
            resolved_gpui(app, product["gpui_sha256"], temp)
            require(elf(app) == product["elf_sha256"] and elf(libs) == product["gpui_sha256"]
                    and sha(app.parent / "Info.plist") == product["info_sha256"], "product changed during run")
        check_tree(client, current, old)
        if label != "A":
            current = switch(client, "restore-after-" + label, current, variants["A"], old)
    announce("observations", client=CLIENT, base=BASE, controls=baseline, checks=verified,
             products=builds, baseline_sha256=digest(variants["A"]))
    require(verified == {key:True for key in PROBES} and len(builds) == 4, "partial evidence only")


if __name__ == "__main__":
    require(sys.argv[1:] == ["run"], "only reviewed run")
    run()
