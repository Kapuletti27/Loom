#!/usr/bin/env python3
"""Exercise 3882 in a disposable, pinned Linux Debug TelegramHost checkout."""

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
BASE = "13af136e1e47e3cf0c5973887dacff2431a30814"
LOOM = "352b934c7837bc68d828ea7ca05b403dfac044e1"
HOST = "packages/TelegramHost/"
CANDIDATE = os.environ["CANDIDATE"]
INPUTS = {
    "packages/TelegramHost/Package.swift": "4286359ecc877d0554193b845b84f1af81afa683",
    "packages/TelegramHost/Sources/TelegramStart/StartAccounts.swift": "33b4d9ae69de5b8d03589cb8355d6ab75bd5e5da",
    "packages/TelegramHost/Sources/TelegramStart/StartPages.swift": "03fd7343314f15be393a87ba3adb5ee416b4f229",
    "packages/TelegramHost/Sources/TelegramDesktop/main.swift": "f72eb513ae2af2f1dbdae8885b1a0162ee83bdf9"
}

def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def once(source, needle, substitute):
    require(source.count(needle) == 1, "missing or ambiguous fixture anchor " + needle[:66])
    return source.replace(needle, substitute)


def patched(package, accounts, pages, main, revision):
    require(revision in (BASE, CANDIDATE), "unexpected revision")
    needle = '.target(name: "TelegramStart", dependencies: ['
    package = once(package, needle, needle + '\n            .product(name: "AccountTestSupport", package: "TelegramContext"),')
    accounts = once(accounts, "import Foundation\n", "import Foundation\nimport AccountTestSupport\n")
    accounts = once(accounts, "SystemProxyEngineFactory(RustNetworkEngineFactory(), follower: systemProxy)", "OfflineServer()")
    pages = once(pages, "import Foundation\n", "import Foundation\nimport FeatureNavigation\n")
    inc = once((HERE / "Panels.swift.inc").read_text(), "__REVISION__", revision)
    needle = "    private func advance() {"
    pages = once(pages, needle, inc + "\n" + needle)
    needle = "        guard var page = shown else { return openNext(in: context) }"
    pages = once(pages, needle, '        if waiting.first?.id == "sample.panels" { return checkPanels(context) }\n' + needle)
    needle = '    LoomHostProgram.filmEncoders = StartServices.filmEncoders()'
    main = once(main, needle, needle + '''
    if ProcessInfo.processInfo.environment["TG_PANEL_MODE"] != "missing" {
        guard let bus = HostPortalBus.connect(), !bus.uniqueName.isEmpty else { exit(72) }
        report("panel3882 connected")
        panelWatch = bus.onServiceLoss { report("panel3882 lost") }
    }''')
    main = once(main, 'let given = Array(CommandLine.arguments.dropFirst())', 'var panelWatch: PlatformObservation?\nlet given = Array(CommandLine.arguments.dropFirst())')
    return [s.encode() for s in (package, accounts, pages, main)]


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
        with tempfile.TemporaryDirectory(prefix="check3882-") as tmp:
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



def stop(process):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=6)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def exercise(app, revision, mode, home):
    for name in ("profile", "fixtures", "runtime", "Folder", "config"):
        (home / name).mkdir(mode=0o700)
    (home / "letters.txt").write_text("offline sample\n")
    pages = home / "pages.jsonl"
    pages.write_text('{"id":"sample.panels"}\n')
    cmd = [str(app), "--root", str(home / "profile"), "--sample", str(home / "fixtures"),
           "--pages", str(pages), "--day", "--size", "1200x780"]
    env = {k: v for k, v in os.environ.items() if k in {
        "PATH", "DISPLAY", "XAUTHORITY", "LD_LIBRARY_PATH", "LIBGL_ALWAYS_SOFTWARE", "GDK_BACKEND", "XDG_SESSION_TYPE"
    }}
    env.update(TG_ISOLATED_PROFILE=home.name, TG_PANEL_BUILD=revision, TG_PANEL_MODE=mode, TG_PANEL_FIXTURE=str(home),
               LANG="C.UTF-8", HOME=str(home), GTK_USE_PORTAL="0", GSETTINGS_BACKEND="memory",
               XDG_CONFIG_HOME=str(home / "config"), XDG_CACHE_HOME=str(home / "cache"),
               XDG_DATA_HOME=str(home / "data"), XDG_STATE_HOME=str(home / "state"), XDG_RUNTIME_DIR=str(home / "runtime"))
    bus = wm = proc = None
    address = "unix:path=" + str(home / "bus")
    env["DBUS_SESSION_BUS_ADDRESS"] = address
    options = dict(cwd=home, env=env, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=isolate)
    def xdo(*args):
        result = subprocess.run(["xdotool", *args], stdout=subprocess.PIPE, timeout=4, **options)
        return result.stdout.decode().strip()
    def chooser():
        for win in xdo("search", "--onlyvisible", "--class", "zenity").splitlines():
            pid = xdo("getwindowpid", win)
            try:
                info = Path("/proc") / pid
                if pid.isdigit() and (info / "comm").read_text().strip() == "zenity" and int((info / "stat").read_text().split()[3]) == proc.pid:
                    return win
            except OSError:
                continue
        return None
    log = home / "sample.log"
    try:
        if mode != "missing":
            config = home / "bus.conf"
            config.write_text('<busconfig><type>session</type><listen>' + address + '</listen>'
                              '<policy context="default"><allow own="*"/><allow send_destination="*"/>'
                              '<allow receive_sender="*"/></policy></busconfig>')
            bus = subprocess.Popen(["dbus-daemon", "--config-file=" + str(config), "--nofork", "--print-address=1"],
                                   stdout=subprocess.PIPE, **options)
            require(bus.stdout.readline().decode().startswith(address), "private session bus failed")
        wm = subprocess.Popen(["openbox","--sm-disable"], stdout=subprocess.DEVNULL, **options)
        time.sleep(1)
        require(wm.poll() is None, "openbox failed")
        start = time.monotonic()
        with log.open("wb") as out:
            proc = subprocess.Popen(cmd, cwd=app.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=out, env=env, preexec_fn=isolate)
        events, dialogs, cpu = [], [], []
        end = start + 150
        handled = None
        while time.monotonic() < end:
            try:
                stats = (Path("/proc") / str(proc.pid) / "stat").read_text().split()
                cpu.append((time.monotonic(), (int(stats[13]) + int(stats[14])) / os.sysconf("SC_CLK_TCK")))
            except OSError:
                pass
            lines = log.read_text(errors="replace").splitlines()
            found = [line.split("panel3882 ",1)[1] for line in lines if "panel3882 " in line]
            for event in found[len(events):]:
                print(mode, event[:140], flush=True)
                events.append(event)
                if event.startswith("ready "):
                    expected = "HeadlessFilePanels" if mode == "missing" and revision == BASE else "DesktopFilePanels"
                    require(event == "ready " + expected, "unexpected file service")
                    if mode != "missing":
                        require("connected" in events and "lost" not in events, "initial portal connection unverified")
                    if mode == "lost":
                        require(bus.poll() is None, "bus died before disconnect")
                        stop(bus)
                        for _ in range(60):
                            if "panel3882 lost" in log.read_text(errors="replace"):
                                break
                            time.sleep(0.1)
                        else:
                            raise ValueError("no disconnect observed")
                    (home / "go").touch()
                if event.startswith("show "):
                    handled = None
                    end = time.monotonic() + 32
            if proc.poll() is not None:
                break
            if events and events[-1].startswith("show ") and handled is None:
                win = chooser()
                if win:
                    action = events[-1].split()[1]
                    dialogs.append(action)
                    handled = win
                    chosen_pid = xdo('getwindowpid', win)
                    time.sleep(0.65)
                    xdo("windowactivate", "--sync", win)
                    require(xdo("getactivewindow") == win, "dialog did not receive focus")
                    if action in ("open","folder"):
                        xdo("key", "ctrl+l")
                        time.sleep(0.35)
                        xdo("key", "ctrl+a")
                        xdo("type", "--delay", "22", str(home / ("letters.txt" if action == "open" else "Folder")))
                        time.sleep(0.8)
                    xdo("key", "Escape" if action == "cancel" else "Return")
                    if action in ("folder", "open"):
                        time.sleep(1.2)
                        latest = [line for line in log.read_text(errors="replace").splitlines() if "panel3882 " in line]
                        if (len(latest) == len(events) and chooser() == win and xdo("getwindowpid", win) == chosen_pid
                                and xdo("getactivewindow") == win):
                            xdo("key", "alt+o")
                    print(mode, "zenity", action, flush=True)
            time.sleep(0.15)
        if len(cpu) > 1:
            seconds = cpu[-1][0] - cpu[0][0]
            print(mode, "whole exercise seconds", round(seconds, 3), "process % of one core", round(100*(cpu[-1][1]-cpu[0][1])/seconds, 3))
        if proc.poll() != 0:
            print("last messages", [line[:170] for line in lines[-8:]])
        require(proc.poll() == 0, "sample failure or timeout")
        require(len([e for e in events if e.startswith("result ")]) == 4, "callback count")
        missing = revision == BASE and mode in ("missing", "lost")
        expected = "none,failed,failed,failed" if missing else "chosen,chosen,chosen,cancelled"
        require(events[-1] == "done " + expected, "unexpected outcomes for " + mode)
        require(dialogs == ([] if missing else ["open","folder","save","cancel"]), "unexpected dialogs")
        require(not xdo("search", "--onlyvisible", "--class", "zenity"), "orphan dialog")
    finally:
        stop(proc)
        stop(bus)
        stop(wm)


def run(client, revision):
    private_display()
    app = (client / HOST / ".build/debug/Telegram").resolve()
    require(app.is_file() and app.is_relative_to((client / HOST / ".build").resolve()), "missing Debug Telegram")
    errors = []
    for mode in ("missing", "connected", "lost"):
        try:
            with tempfile.TemporaryDirectory(prefix="files3882-") as folder:
                exercise(app, revision, mode, Path(folder))
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            errors.append((mode, str(error)[:175]))
    require(not errors, str(errors))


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
        print(f"Sample 3882 {args.action} failed: {reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
