"""python3 check_preview.py BINARY FIXTURES RESULTS before|after  (Ubuntu 24.04)"""
import argparse
import csv
import io
import json
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys
import tempfile
import time


EXPECTED = "Telegram مرحبا".encode()
FILE = "ReportApril.rtf"


def command(*args, data=None, optional=False):
    result = sp.run(args, input=data, stdout=sp.PIPE, stderr=sp.DEVNULL, timeout=10)
    if result.returncode and not optional:
        raise RuntimeError(f"{args[0]} returned {result.returncode}")
    return result.stdout


def windows(*query):
    return set(command("xdotool", "search", "--onlyvisible", *query, optional=True).decode().split())


def snapshot(window):
    return command("import", "-silent", "-window", window, "png:-", optional=True)


def words(png, mode):
    scaled = command("convert", "png:-", "-resize", "200%", "-colorspace", "Gray",
                     "-auto-level", "png:-", data=png)
    tsv = command("tesseract", "stdin", "stdout", "-l", "eng", "--psm", mode, "tsv", data=scaled)
    return [r for r in csv.DictReader(io.StringIO(tsv.decode(errors="replace")), delimiter="\t",
                                      quoting=csv.QUOTE_NONE) if r.get("text", "").strip()]


def normalized(text):
    return re.sub("[^a-z0-9]", "", text.casefold()).translate(str.maketrans("1i", "ll"))


def locate(app, control, out, state):
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        if app.poll() is not None:
            raise RuntimeError(f"Telegram exited before showing fixture: {app.returncode}")
        # Some hosts don't set _NET_WM_PID. Only this sample runs in this X session.
        targets = windows("--pid", str(app.pid)) or windows("--class", "Telegram|gpui") or windows("--name", "Telegram")
        for window in targets:
            geometry = command("xdotool", "getwindowgeometry", "--shell", window, optional=True)
            dimensions = dict(re.findall(rb"(WIDTH|HEIGHT)=(\d+)", geometry))
            if int(dimensions.get(b"WIDTH", 0)) < 350 or int(dimensions.get(b"HEIGHT", 0)) < 200:
                continue
            png = snapshot(window)
            if not png:
                continue
            (out / "chat.png").write_bytes(png)
            if (control / "ready").is_file():
                key = (control / "ready").read_text().strip()
                if key:
                    state.update(row_ready=key, filename=FILE)
                    return window
        time.sleep(0.7)
    raise TimeoutError("No realized local RTF attachment in Telegram")


def measure(app, window, visible):
    def sample():
        if app.poll() is not None:
            raise RuntimeError(f"Telegram exited: {app.returncode}")
        info = command("xwininfo", "-id", window)
        if b"Map State:" not in info or (b"Map State: IsViewable" in info) != visible:
            raise RuntimeError("Unexpected window visibility")
        fields = Path(f"/proc/{app.pid}/stat").read_bytes().rsplit(b") ", 1)[1].split()
        return time.monotonic(), int(fields[11]) + int(fields[12])

    time.sleep(4)
    start, before = sample()
    time.sleep(60)
    end, after = sample()
    seconds = (after - before) / os.sysconf("SC_CLK_TCK")
    return dict(elapsed_s=round(end - start, 3), cpu_s=round(seconds, 4),
                cpu_percent_one_core=round(100 * seconds / (end - start), 3))


def viewers():
    pattern = "sushi|NautilusPreviewer"
    ids = windows("--class", pattern) | windows("--classname", pattern)
    # A GJS-based Sushi version may expose only "Gjs" as its window class.
    for window in windows("--class", ".*") - ids:
        pid = command("xdotool", "getwindowpid", window, optional=True).strip()
        if not pid.isdigit():
            continue
        try:
            argv = Path("/proc", pid.decode(), "cmdline").read_bytes().lower()
        except OSError:
            continue
        if b"sushi" in argv or b"nautiluspreviewer" in argv:
            ids.add(window)
    return ids


def observe(tmp, previous, old_viewers, out, state):
    error = "An error occurred, please try again later."
    after = state["phase"] == "after"
    token = normalized("Telegram" if after else "An error occurred")
    if not token:
        raise ValueError("Empty viewer OCR target")
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        for path in set(tmp.rglob("*.txt")) - previous:
            if path.is_symlink() or not path.resolve().is_relative_to(tmp) or not path.is_file():
                continue
            if path.stat().st_size > 65536:
                continue
            state["txt_seen"] = True
            raw = path.read_bytes()
            match = raw == EXPECTED if after else error.casefold() in raw.decode(errors="replace").casefold()
            if not match and not after:
                match = raw.strip().lower() == b"unknown error"
                if match:
                    token = normalized("unknown error")
            if match:
                state.update(txt_match=True, txt_bytes=len(raw))
        for window in viewers() - old_viewers:
            png = snapshot(window)
            if not png:
                continue
            state["viewer_mapped"] = True
            if state["viewer_text"]:
                break
            (out / "viewer.png").write_bytes(png)
            for mode in ("11", "6"):
                if token in normalized(" ".join(row["text"] for row in words(png, mode))):
                    state["viewer_text"] = True
                    break
        if state["txt_match"] and state["viewer_text"]:
            return
        time.sleep(0.5)
    raise TimeoutError("Need both matching new TMPDIR .txt and visible text in new Sushi window")


def session(args, out, state):
    tmp = Path(os.environ["TMPDIR"]).resolve()
    root = tmp.parent / "root"
    root.mkdir(mode=0o700)
    wm = sp.Popen(["openbox", "--sm-disable"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    app = None
    log = (tmp.parent / "telegram-stderr").open("wb")
    try:
        time.sleep(1)
        if wm.poll() is not None:
            raise RuntimeError("Openbox failed to start")
        control = tmp.parent / "control"
        control.mkdir(mode=0o700)
        app = sp.Popen([args.binary, "--root", root, "--sample", args.fixtures,
                        "--open", "chat.screen", "--peer", "7770002", "--day", "--size", "1200x780"],
                       cwd=args.binary.parent, env=dict(os.environ, RTF_SAMPLE_CONTROL=str(control)),
                       stdout=sp.DEVNULL, stderr=log)
        window = locate(app, control, out, state)
        command("xdotool", "windowactivate", "--sync", window)
        state["idle_chat"] = measure(app, window, True)
        command("xdotool", "windowminimize", "--sync", window)
        state["idle_minimized"] = measure(app, window, False)
        command("xdotool", "windowmap", "--sync", window)
        command("xdotool", "windowactivate", "--sync", window)
        time.sleep(2)
        png = snapshot(window)
        if not png or command("xdotool", "getactivewindow").decode().strip() != window:
            raise RuntimeError("Could not restore the sample chat")
        (out / "chat.png").write_bytes(png)
        previous, old_viewers = set(tmp.rglob("*.txt")), viewers()
        (control / "open").touch(exist_ok=False)
        deadline = time.monotonic() + 15
        while not (control / "sent").exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        if not (control / "sent").exists():
            raise RuntimeError("No attachment button event")
        state["row_activated"] = (control / "sent").read_text().strip()
        if state["row_activated"] != state["row_ready"]:
            raise RuntimeError("Attachment row changed")
        observe(tmp, previous, old_viewers, out, state)
    except Exception:
        # Only the isolated sample app runs on this X server with a clean environment.
        state["windows"] = [command("xprop", "-id", window, "WM_CLASS", "_NET_WM_NAME",
                                    optional=True).decode(errors="replace")[:200]
                            for window in sorted(windows("--class", ".*"))[:10]]
        with (tmp.parent / "telegram-stderr").open("rb") as stream:
            stream.seek(max(0, os.fstat(stream.fileno()).st_size - 8192))
            state["warnings"] = [line[:240] for line in stream.read().decode(errors="replace").splitlines()
                                 if re.search("error|failed|fatal|missing|cannot|warning", line, re.I)][-6:]
        raise
    finally:
        log.close()
        for process in (app, wm):
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except sp.TimeoutExpired:
                    process.kill()
                    process.wait()


def isolated(args, out):
    with tempfile.TemporaryDirectory(prefix="telegram-preview-") as folder:
        base = Path(folder).resolve()
        env = {k: os.environ[k] for k in ("PATH", "LD_LIBRARY_PATH") if k in os.environ}
        for key in ("HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "TMPDIR"):
            directory = base / key
            directory.mkdir(mode=0o700)
            env[key] = str(directory)
        env.update(LANG="C.UTF-8", GDK_BACKEND="x11", NO_AT_BRIDGE="1", LIBGL_ALWAYS_SOFTWARE="1",
                   XDG_SESSION_TYPE="x11", PREVIEW_PRIVATE_SESSION=str(base))
        process = sp.Popen(["xvfb-run", "-a", "-s", "-screen 0 1440x960x24 -nolisten tcp",
                            "dbus-run-session", "--", sys.executable, Path(__file__).resolve(),
                            args.binary, args.fixtures, args.results, args.phase],
                           env=env, start_new_session=True, cwd=base)
        try:
            code = process.wait(timeout=305)
        except sp.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            code = 124
        if not (out / "result.json").exists():
            report = dict(phase=args.phase, ok=False, error="Private session failed or timed out", code=code)
            (out / "result.json").write_text(json.dumps(report) + "\n")
            print(json.dumps(report))
            return 1
        return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "fixtures", "results"):
        parser.add_argument(name, type=lambda p: Path(p).resolve())
    parser.add_argument("phase", choices=("before", "after"))
    args = parser.parse_args()
    out = args.results / args.phase
    if "PREVIEW_PRIVATE_SESSION" not in os.environ:
        out.mkdir(parents=True, exist_ok=False)
        return isolated(args, out)
    base = Path(os.environ["PREVIEW_PRIVATE_SESSION"])
    if base != Path.cwd() or not base.name.startswith("telegram-preview-") or Path(os.environ["TMPDIR"]) != base / "TMPDIR":
        raise RuntimeError("No isolated test environment")
    state = dict(phase=args.phase, row_ready=None, row_activated=None, txt_seen=False, txt_match=False,
                 viewer_mapped=False, viewer_text=False, ok=False)
    try:
        session(args, out, state)
        state["ok"] = True
    except Exception as exc:
        state["error"] = str(exc)
    (out / "result.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(state), flush=True)
    return 0 if state["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
