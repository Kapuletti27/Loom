"""Build one full Linux Telegram sample with the instrumented GPUI dependency."""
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
CLIENT = "6884dfa840d54df5a4e3afb10adeebb278990d31"
BASE = "0632493b11fe8f18b3ade96536981f67b4f494f7"
PIN = "b0459f8e71d4158a9f16756f32743f3c06c06c99"
IOS = "ab2c2ee06f717e6dbec69c5429e68085cc60f389"
BRANCH = "verify/linux-cpu-frames-6884dfa8-29"
MODULES = ("packages/Loom", "third-party/widget-sandbox", "third-party/twidget", "submodules/tlottie",
           "submodules/tg_owt", "submodules/tgcalls", "submodules/libprisma", "submodules/tinyasr", "tools/agent-harness")
NESTED = ("third-party/mtproto-engine", "third-party/td/td")
ROWS = "packages/ChatListUI/Sources/ChatListUI/ChatListLoomBody.swift"
CHAT = "packages/ChatInputPanel/Sources/ChatInputPanel/ChatInputView.swift"
WINDOW = "rust/window/Cargo.toml"
LOOM = "packages/Loom/Devkit/gpui"
CRATES = ("gpui", "gpui_platform", "gpui_renderer_cpu", "gpui_renderer_wgpu", "gpui_renderer_metal")
READY = b"""        #if os(Linux) && DEBUG
        if ProcessInfo.processInfo.environment["LOOM_OFFLINE_IDLE"] == "1",
           let directory = ProcessInfo.processInfo.environment["HOME"],
           CommandLine.arguments.dropFirst().starts(with: ["--root", directory + "/profile", "--sample",
                                                            directory + "/empty", "--open", "chat.screen",
                                                            "--peer", "7770002", "--day"]),
           chatInteraction.peerId.toInt64() == 7_770_002, chatInteraction.mode == .history {
            try? Data("offline-history-7770002".utf8).write(to: URL(fileURLWithPath: directory + "/chat-ready"),
                                                            options: .atomic)
        }
        #endif
"""
LIST_READY = br"""        #if os(Linux) && DEBUG
        if order.count >= 14, ProcessInfo.processInfo.environment["GPUI_SAMPLE_ARM"] == "pairs",
           ProcessInfo.processInfo.environment["TG_OFFLINE_SEED_CHATS"] == "16",
           let directory = ProcessInfo.processInfo.environment["HOME"],
           CommandLine.arguments.dropFirst().starts(with: ["--root", directory + "/profile", "--sample",
                                                            directory + "/empty", "--day"]) {
            let target = URL(fileURLWithPath: directory + "/list-ready")
            if !FileManager.default.fileExists(atPath: target.path) {
                try? Data("offline-list-16".utf8).write(to: target, options: .atomic)
            }
        }
        #endif
"""
HIT = br"""        #if os(Linux) && DEBUG
        if key != nil, ProcessInfo.processInfo.environment["GPUI_SAMPLE_ARM"] == "pairs" {
            FileHandle.standardError.write(Data("GPUI_ROW\n".utf8))
        }
        #endif
"""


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


def diagnostic(line):
    line = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
    if not line or re.search(r"password|secret|auth[=:]|bearer |x-access-token|token=|credential|authorization|key[=:]", line, re.I):
        return ""
    line = re.sub(r"https?://[^ ]+", "[url]", line)
    line = line.replace(os.environ.get("GITHUB_WORKSPACE", "/home/runner/work/gpui/gpui"), "$workspace")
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
    errors = []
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
                if len(errors) < 12 and re.search(r"\.swift:\d+:\d+: (?:fatal )?error|^error\[E[0-9]+\]|^error: failed to compile", value):
                    errors.append(value)
                if len(evidence) < 22 and re.search(r"error[:\[]|failed to|not found|not installed|no such|missing|Caused by:|exit status|failed command|command .* returned|Cannot |undefined reference|linker command failed|ld.lld:|fatal:|\.swift:\d+:\d+: (?:fatal )?error", value, re.I):
                    evidence.append(value)
    announce("end", stage=name, code=code, seconds=round(monotonic() - start, 2), sha256=sha(log),
             available_gib=shutil.disk_usage(temp).free >> 30, compiler=errors, evidence=evidence[:5], last_lines=list(tail) if code else [])
    require(code == 0, "stage failed " + name)
    return last



def changes(chat, rows, window, core):
    require(blob(rows) == "85e2c6fd7d48f9f2779afffa64fa2f8ecf7a4554", "wrong chat list")
    ready = b"        order = result.keys\n"
    key = b"        highlightedKey = key\n"
    require(rows.count(ready) == rows.count(key) == 1 and LIST_READY not in rows and HIT not in rows, "highlight anchors")
    listing = rows.replace(ready, ready + LIST_READY).replace(key, key + HIT)
    require(blob(chat) == "fc225afa387c98c71dc080d96b2a9d65b5f2aca3" and blob(window) == "2a044c301fd1a9b85f38c1c86a961ad9559f9c66", "host revision")
    anchor = b"        bindIncomingTypingDraft(for: chatInteraction.chatLocation, animated: false)\n"
    require(chat.count(anchor) == 1 and READY not in chat and b"[patch." not in window, "ambiguous probe anchor")
    patch = '\n[patch."https://github.com/TelegramMessenger/gpui"]\n'
    for name in CRATES:
        patch += name + " = { path = " + json.dumps(str(core / "crates" / name)) + " }\n"
    return chat.replace(anchor, anchor + READY), listing, window + patch.encode()


def attach(client, core):
    require(git(core, "rev-parse", "HEAD") == PIN and not git(core,"status","--porcelain"), "original gpui required")
    require(git(client,"rev-parse","HEAD:packages/Loom") == BASE, "wrong submodule")
    for name, expected in {
        LOOM + "/Cargo.toml":"097dbc2ff0c5dfed3d3c332dace5072c8dd549e3",
        LOOM + "/Cargo.lock":"772f5bd9947e2f2528bb25be6ff3341ce91be46c",
        "packages/TelegramHost/build.py":"15e9f8e751ca77194d83ff36d78ff35921e2eaaf",
        "tools/engine/stage.py":"91990189857a6546bbd8acaa7e352d41a34f3e6d"
    }.items():
        require(blob((client / name).read_bytes()) == expected, "wrong source " + name)
    work = HERE / "renderer.patch"
    require(sha(work) == "b102116dd309ff2d53e2a1ec6d8b0da5c55d7170089c7b98c1d54b5f62121f0c", "wrong probe")
    for phase in (["--check"], []):
        git(core, "apply", "--whitespace=error-all", *phase, str(work))
    dp, rp = "crates/gpui/src/scene/damage.rs", "crates/gpui_renderer_cpu/src/renderer.rs"
    require(git(core, "diff", "--name-only").splitlines() == [rp], "extra diagnostics")
    require(blob((core / dp).read_bytes()) == "991b6c71d11dd38bbec922d064783b834fe6eb4f" and
            sha(core / rp) == "ac2e725188eee0f0c6d1c0a57cd5e213165365c45e5ff77b6ef0e91b1665aac1", "diagnostic source mismatch")
    before = [(client / p).read_bytes() for p in (CHAT, ROWS, WINDOW)]
    marked, listing, patched = changes(*before, core)
    for name, data in [(CHAT,marked), (ROWS,listing), (WINDOW,patched)]:
        target = client / name
        require(target.resolve() == target and target.is_file(), "unexpected path")
        target.write_bytes(data)
    announce("sample-inputs", client=CLIENT, engine=BASE, gpui=PIN, probe=sha(work),
             list_view=blob(listing), sample_view=blob(marked), sample_manifest=blob(patched), renderer=sha(core / rp))


def verify_link(client, core):
    lock = client / "rust/window/Cargo.lock"
    # Match the Linux host build, not an isolated gpui test executable.
    arg = ["cargo","metadata","--format-version","1","--offline","--locked","--filter-platform","host-tuple",
           "--manifest-path", str(client / WINDOW)]
    packages = json.loads(sp.check_output(arg, cwd=client / LOOM, timeout=120))["packages"]
    used = set()
    for package in packages:
        name = package["name"]
        if name in CRATES:
            require(package["source"] is None and Path(package["manifest_path"]) == core / "crates" / name / "Cargo.toml",
                    "unexpected source " + name)
            used.add(name)
    require({"gpui","gpui_platform","gpui_renderer_cpu"}.issubset(used), "missing CPU renderer")
    announce("linked-paths", crates=sorted(used), cargo_lock=sha(lock))


def measure(app, temp, label):
    sample = HERE / "sample.py"
    result = temp / (label + ".json")
    sp.run([*network_jail(), sample, "sample", app, label, result], cwd=temp, timeout=290, check=True)
    data = json.loads(result.read_bytes())
    if label == "pairs":
        s = data["draw"]
        require(s["all"]["n"] == data["raster_matches"] > 0, "mismatched frames")
        require(s["affected"]["n"] == s["order0"]["n"] + s["order1"]["n"], "missing frame order")
        announce("pairs", **{k: v for k,v in data.items() if k not in ("segments", "examples")})
        announce("groups", segments=data["segments"])
        for i in range(0, len(data["examples"]), 16):
            announce("affected-frames", rows=data["examples"][i:i+16])
    else:
        runpy.run_path(str(sample))["validate"](data, label)
        announce("cpu", label=label, **{k:x["summary"] for k,x in data["phases"].items()})
    return data


def run():
    env = os.environ
    require(sys.platform == "linux" and env["GITHUB_ACTIONS"] == "true" and env["RUNNER_ENVIRONMENT"] == "github-hosted"
            and env["GITHUB_REPOSITORY"] == "Kapuletti27/Loom" and env["GITHUB_EVENT_NAME"] == "push"
            and env["GITHUB_RUN_ATTEMPT"] == "1" and env["GITHUB_REF"] == "refs/heads/" + BRANCH
            and env["GITHUB_ACTOR"] == env["GITHUB_TRIGGERING_ACTOR"] == "Kapuletti27", "dedicated run only")
    folder = Path(env["GITHUB_WORKSPACE"]).resolve(strict=True)
    require(HERE == folder / "driver/.probe/cpu-paired-frames", "unexpected driver")
    temp = Path(env["RUNNER_TEMP"]).resolve(strict=True) / "paired-frames"
    temp.mkdir()
    client, core = folder / "client", folder / "core"
    require(client.resolve() == client and core.resolve() == core, "unexpected source directory")
    modules(client)
    require(shutil.disk_usage(folder).free >= 24 * (1 << 30), "insufficient disk space")
    engine = temp / "engine"
    monitor("stage", ["python3","-B","tools/engine/stage.py",engine,"--jobs","4"], client, temp, 1800)
    require((engine / "Package.swift").is_file() and (engine / "native/Cargo.toml").is_file(), "incomplete engine")
    attach(client, core)
    last = monitor("telegram", ["python3","-B","-u","packages/TelegramHost/build.py",
                   "--engine",engine,"--configuration","debug","--jobs","4"], client, temp, 14580)
    app = Path(last)
    require(app.name == "Telegram" and app.is_absolute() and app.resolve().is_relative_to(client / "packages/TelegramHost/.build"),
            "unexpected product")
    verify_link(client, core)
    libs = client / LOOM / "target/release/libloom_gpui.so"
    binary, library = elf(app), elf(libs)
    resolved_gpui(app, library, temp)
    announce("products", telegram=binary, gpui=library)
    results = {}
    for label in ("pairs","before","after"):
        require(elf(app) == binary and elf(libs) == library, "binary changed")
        try:
            results[label] = measure(app, temp, label)
        except (sp.CalledProcessError, sp.TimeoutExpired) as exc:
            announce("sample-failure", label=label, kind=type(exc).__name__)
    require(set(results) == {"pairs","before","after"}, "incomplete process measurements")
    evidence = results["pairs"]
    announce("result", active_highlights=evidence["highlights"], compared=evidence["raster_matches"],
             affected=evidence["draw"]["affected"]["n"])


if __name__ == "__main__":
    run()
