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
CLIENT = "d967cb3006b0dec0180770b0358b1970e74dbaba"
BASE = "634dcf17663bde9374bef203a6ad44b768241d48"
PIN = "b0459f8e71d4158a9f16756f32743f3c06c06c99"
IOS = "2efda7549bf859b3dbb66d81012616d4b70ec80d"
BRANCH = "verify/x11-frame-causes-2efda754-29"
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
        if order.count >= 14, ProcessInfo.processInfo.environment["GPUI_SAMPLE_ARM"] == "list",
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


RICH_TEXT = "submodules/TelegramCore/Sources/SyncCore/SyncCore_RichText.swift"
RICH_SCHEMA = "submodules/TelegramCore/FlatSerialization/Models/RichText.fbs"
READER = "packages/InstantPageRendering/Sources/InstantPageCore/Article/InstantPageSuspiciousSender.swift"


def check_rich_text(reader, model, schema):
    require(b".textCustom(child, _)" in reader, "unexpected InstantPage reader")
    require(b"case textCustom(text: RichText, type: MessageTextEntityType.CustomEntityType)" in model,
            "TelegramCore lacks the two-field RichText.textCustom required by InstantPage")
    require(b"    RichText_Custom\n}" in schema and
            b"table RichText_Custom {\n    text:RichText (id: 0, required);\n    type:int (id: 1);\n}" in schema,
            "incompatible RichText_Custom FlatBuffers schema")
    require((blob(reader), blob(model), blob(schema)) == (
        "b57f9131b20cfe5d50abf306e40e4a052b72e961", "9a7ef98bdf7a7d8b4053b61a2af7f3e7327b7142", "52f3813fcaf1791464c4dc79d1ec9e5e8da8dba9"
    ), "unreviewed InstantPage or TelegramCore sources")


def preflight(client):
    ios = client / "submodules/telegram-ios"
    require(git(client, "rev-parse", "HEAD:submodules/telegram-ios") == "3424044f5e30f889be71d1c5f54e7dd8f7614a12",
            "changed client dependency")
    require(git(ios, "rev-parse", "HEAD^") == "21b24371dfa974b65acda91691c2acdcbd637d48", "changed mirror parent")
    check_rich_text((client / READER).read_bytes(), (ios / RICH_TEXT).read_bytes(), (ios / RICH_SCHEMA).read_bytes())
    announce("compatible", reader=blob((client / READER).read_bytes()), model=blob((ios / RICH_TEXT).read_bytes()),
             schema=blob((ios / RICH_SCHEMA).read_bytes()), mirror=IOS)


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
    require(blob(rows) == "c6e71b20db36da3dc231e38e4d89558cc1aa5531", "wrong chat list")
    ready = b"        order = result.keys\n"
    require(rows.count(ready) == 1 and LIST_READY not in rows, "chat list anchor")
    listing = rows.replace(ready, ready + LIST_READY)
    require(blob(chat) == "b7b33e5b6a654e86346795edd4622fce19c89a03" and blob(window) == "2a044c301fd1a9b85f38c1c86a961ad9559f9c66", "host revision")
    anchor = b"        bindIncomingTypingDraft(for: chatInteraction.chatLocation, animated: false)\n"
    require(chat.count(anchor) == 1 and READY not in chat and b"[patch." not in window, "ambiguous probe anchor")
    patch = '\n[patch."https://github.com/TelegramMessenger/gpui"]\n'
    for name in CRATES:
        patch += name + " = { path = " + json.dumps(str(core / "crates" / name)) + " }\n"
    return chat.replace(anchor, anchor + READY), listing, window + patch.encode()


def trace_patch(root, name, checksum, blobs):
    work = HERE / name
    require(sha(work) == checksum, "diagnostic changed " + name)
    for file, pair in blobs.items():
        target = root / file
        require(target.resolve() == target and blob(target.read_bytes()) == pair[0], "wrong source " + file)
    for phase in (["--check"], []):
        git(root, "apply", "--whitespace=error-all", *phase, str(work))
    require(git(root, "diff", "--name-only").splitlines() == sorted(blobs), "extra edits " + name)
    for file, pair in blobs.items():
        require(blob((root / file).read_bytes()) == pair[1], "unexpected edit " + file)


def attach(client, core):
    require(git(core, "rev-parse", "HEAD") == PIN and not git(core,"status","--porcelain"), "original gpui required")
    require(git(client,"rev-parse","HEAD:packages/Loom") == BASE, "wrong submodule")
    for name, expected in {
        LOOM + "/Cargo.toml":"097dbc2ff0c5dfed3d3c332dace5072c8dd549e3",
        LOOM + "/Cargo.lock":"49af01ee8502d8f6650d0a74ef8a92212437cd79",
        "packages/TelegramHost/build.py":"444f625b61c207ead62c2fa20bb80dc59d59ab91",
        "tools/engine/stage.py":"249d94786d3de609946a64ddc920c0334fcc837b"
    }.items():
        require(blob((client / name).read_bytes()) == expected, "wrong source " + name)
    trace_patch(core, "gpui.patch", "1573bb084ba2a3ddaf0e896f849bedc4372ef192cb167b33c0b9dedd7da31b82", {
        "crates/gpui/src/gpui.rs": ("025702ba6619c3915f7e9d50810f9caf9ef661ce", "86edda72245965f577dda028c39a40fbb8f0a4d1"),
        "crates/gpui/src/window.rs": ("558c73a4acabf1ae899a144860c7a73f10d2d05f", "3dc0863b0f9d25ef94c6718b31215637a11dab90"),
        "crates/gpui_platform_linux/src/linux/x11/client.rs": ("2d4d23d7a024b7e35fcfc28f23014508d5c92a32", "2dc0f01cb23c76238afe466fa756d19cc8e8eba9"),
        "crates/gpui_renderer_cpu/src/renderer.rs": ("9b6319f00c826512c04719975b8a55ed8981fe31", "ec6fff44d1a293368d84eebbd2a78f4f2a8d0fa1"),
    })
    trace_patch(client / "packages/Loom", "loom.patch", "f2664635b634c7f7df59356cb1661e359dc0207389ba3c64b4290acf6c60229f", {
        "Devkit/gpui/src/desktop/window.rs": ("e2df8074c3143b42185a12dbc54d7f08b4760643", "189cada3dafc1c1b3a2d05f5e93ff39473d83ab8"),
    })
    before = [(client / p).read_bytes() for p in (CHAT, ROWS, WINDOW)]
    marked, listing, patched = changes(*before, core)
    for name, data in [(CHAT,marked), (ROWS,listing), (WINDOW,patched)]:
        target = client / name
        require(target.resolve() == target and target.is_file(), "unexpected path")
        target.write_bytes(data)
    announce("sample-inputs", client=CLIENT, engine=BASE, gpui=PIN, list_view=blob(listing),
             sample_view=blob(marked), sample_manifest=blob(patched),
             gpui_probe=sha(HERE / "gpui.patch"), loom_probe=sha(HERE / "loom.patch"))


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
    runpy.run_path(str(sample))["validate"](data, label)
    for phase, values in data["phases"].items():
        announce("cpu", label=label, phase=phase, hz=data["hz"], threads=values["threads"],
                 size=values["size"], **values["summary"])
        if values["counters"]:
            announce("counts", label=label, phase=phase, **values["counters"])
            select = (0, 1, 2, 3, 4, 5, 6, 9, 11, 39, 40, 52, 55, 60)
            announce("intervals", label=label, phase=phase, indices=select,
                     series=[[row[i] for i in select] for row in values["series"]])
    return data


def run():
    env = os.environ
    require(sys.platform == "linux" and env["GITHUB_ACTIONS"] == "true" and env["RUNNER_ENVIRONMENT"] == "github-hosted"
            and env["GITHUB_REPOSITORY"] == "Kapuletti27/Loom" and env["GITHUB_EVENT_NAME"] == "push"
            and env["GITHUB_RUN_ATTEMPT"] == "1" and env["GITHUB_REF"] == "refs/heads/" + BRANCH
            and env["GITHUB_ACTOR"] == env["GITHUB_TRIGGERING_ACTOR"] == "Kapuletti27", "dedicated run only")
    folder = Path(env["GITHUB_WORKSPACE"]).resolve(strict=True)
    require(HERE == folder / "driver/.probe/idle-frame-causes", "unexpected driver")
    temp = Path(env["RUNNER_TEMP"]).resolve(strict=True) / "idle-frames"
    temp.mkdir()
    client, core = folder / "client", folder / "core"
    require(client.resolve() == client and core.resolve() == core, "unexpected source directory")
    modules(client)
    preflight(client)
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
    for label in ("reference", "chat", "list"):
        require(elf(app) == binary and elf(libs) == library, "binary changed")
        try:
            results[label] = measure(app, temp, label)
        except (sp.CalledProcessError, sp.TimeoutExpired) as exc:
            announce("sample-failure", label=label, kind=type(exc).__name__)
    require(set(results) == {"reference", "chat", "list"}, "incomplete process measurements")
    require(len({tuple(item["phases"]["visible"]["size"]) for item in results.values()}) == 1, "window sizes")
    announce("complete", environments=list(results), platform="Xvfb", options="debug Swift, release Rust")


if __name__ == "__main__":
    run()
