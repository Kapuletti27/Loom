"""Ubuntu: python3 -u -B check_idle.py BINARY EMPTY_FIXTURES GPUI_SO RESULTS LABEL"""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys
import tempfile
import time


def run(*args, optional=False, data=None):
    result = sp.run(args, input=data, stdout=sp.PIPE, stderr=sp.DEVNULL, timeout=10)
    if result.returncode and not optional:
        raise RuntimeError(f"{args[0]} failed ({result.returncode})")
    return result.stdout


def running(app):
    if app.poll() is not None:
        raise RuntimeError(f"Telegram exited with {app.returncode}")


def library_path(maps, wanted):
    # /proc/maps uses hexadecimal major:minor, decimal inode. Match the file,
    # not just a basename, and reject another loaded copy in the same process.
    found = None
    for line in maps.splitlines():
        fields = line.split(None, 5)
        if len(fields) != 6 or not fields[5].startswith("/"):
            continue
        path = fields[5]
        identity = (*map(lambda part: int(part, 16), fields[3].split(":")), int(fields[4]))
        if identity == wanted and "x" in fields[1]:
            found = path
        if re.fullmatch(r"libloom_gpui\.so(?:\.\d+)*(?: \(deleted\))?", Path(path).name):
            if identity != wanted or path.endswith(" (deleted)"):
                raise RuntimeError(f"Wrong GPUI library loaded: {path}")
    if not found:
        raise RuntimeError("Expected GPUI library has no executable mapping")
    return found


def read_stat(data, page_kib):
    # The executable name can include spaces and ')'. Fields 14,15 and 24
    # are process user/system ticks and current resident pages.
    fields = data.rsplit(b") ", 1)[1].split()
    if fields[0] in (b"Z", b"X"):
        raise RuntimeError("Telegram is no longer running")
    return int(fields[11]) + int(fields[12]), int(fields[21]) * page_kib


def summarize(samples, hz):
    start, ticks, rss = samples[0]
    end, last, final = samples[-1]
    elapsed = end - start
    if elapsed <= 0 or last < ticks or min(s[2] for s in samples) <= 0:
        raise RuntimeError("Invalid /proc samples")
    cpu = (last - ticks) / hz
    return dict(elapsed_s=round(elapsed, 3), cpu_s=round(cpu, 4),
                cpu_percent_one_core=round(100 * cpu / elapsed, 3), samples=len(samples),
                rss_start_kib=rss, rss_end_kib=final, rss_peak_kib=max(s[2] for s in samples))


def window_size(window, visible=True):
    info = run("xwininfo", "-id", window)
    state = re.search(rb"Map State:\s+(\w+)", info)
    wanted = (b"IsViewable",) if visible else (b"IsUnMapped", b"IsUnmapped", b"IsUnviewable")
    if not state or state[1] not in wanted:
        raise RuntimeError(f"Window {window} has unexpected map state")
    if visible and run("xdotool", "getactivewindow").decode().strip() != window:
        raise RuntimeError("Sample chat lost focus")
    return tuple(int(re.search(key + rb":\s+(\d+)", info)[1]) for key in (b"Width", b"Height"))


def locate(app):
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        running(app)
        for option, value in [("--pid", str(app.pid)), ("--class", "Telegram|gpui"), ("--name", "Telegram")]:
            ids = run("xdotool", "search", "--onlyvisible", option, value, optional=True)
            for window in ids.decode().split():
                # Some GPUI windows omit _NET_WM_PID. Only this app uses the private display.
                pid = run("xdotool", "getwindowpid", window, optional=True).strip()
                if pid and pid not in (b"0", str(app.pid).encode()):
                    continue
                geometry = run("xdotool", "getwindowgeometry", "--shell", window, optional=True)
                size = dict(re.findall(rb"(WIDTH|HEIGHT)=(\d+)", geometry))
                if int(size.get(b"WIDTH", 0)) >= 700 and int(size.get(b"HEIGHT", 0)) >= 400:
                    run("xdotool", "windowactivate", "--sync", window)
                    window_size(window)
                    return window
        time.sleep(0.5)
    raise TimeoutError("No visible sample chat window")


def capture(window, filename):
    width, height = window_size(window)
    png = run("import", "-silent", "-window", window, "png:-")
    if not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png) < 1024:
        raise RuntimeError(f"Missing screenshot {filename.name}")
    filename.write_bytes(png)
    pixels = run("convert", "png:-", "-depth", "8", "gray:-", data=png)
    if len(pixels) != width * height or max(pixels) - min(pixels) < 32:
        raise RuntimeError(f"Blank or incomplete screenshot {filename.name}")
    return pixels[-width * 100:]


def measure(app, window, visible, seconds, action=None):
    hz = os.sysconf("SC_CLK_TCK")
    page_kib = os.sysconf("SC_PAGE_SIZE") // 1024
    stat = Path(f"/proc/{app.pid}/stat")
    samples = []
    window_size(window, visible)
    for offset in range(seconds + 1):
        if offset:
            time.sleep(max(0, samples[0][0] + offset - time.monotonic()))
        running(app)
        sample = read_stat(stat.read_bytes(), page_kib)
        samples.append((time.monotonic(), *sample))
        if offset == 0 and action:
            action()
        if offset and offset % 10 == 0:
            window_size(window, visible)
    return summarize(samples, hz)


def damaged(app, window, out, state):
    width, height = window_size(window)
    frames = state["frames"] = []
    previous = None
    for step in range(16):
        if step == 4:
            # One hover in the offline chat list. No click or key is sent.
            run("xdotool", "mousemove", "--window", window, str(width // 8), str(height // 4))
            time.sleep(1)
        running(app)
        window_size(window)
        png = run("import", "-silent", "-window", window, "png:-")
        rgb = run("convert", "png:-", "-depth", "8", "rgb:-", data=png)
        if len(rgb) != width * height * 3:
            raise RuntimeError("Incomplete damage frame")
        if step in (0, 3, 4, 5, 9, 15):
            (out / f"damage-{step}.png").write_bytes(png)
        # These are counts of exact marker colours, not a measure of repainted area.
        frames.append(dict(step=step, changed=None if previous is None else rgb != previous,
                           green=sum(1 for match in re.finditer(b"\\x00\\xc8\\x53", rgb) if match.start() % 3 == 0),
                           red=sum(1 for match in re.finditer(b"\\xff\\x17\\x44", rgb) if match.start() % 3 == 0)))
        previous = rgb
        time.sleep(0.12)
    state["changing_after_hover"] = sum(f["changed"] for f in frames[5:])


def session(args, out, state):
    base = Path.cwd()
    root = base / "profile"
    root.mkdir(mode=0o700)
    wm = sp.Popen(["openbox", "--sm-disable"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    app = None
    try:
        time.sleep(1)
        if wm.poll() is not None:
            raise RuntimeError("Openbox failed to start")
        info = args.library.stat()
        expected = (os.major(info.st_dev), os.minor(info.st_dev), info.st_ino)
        paths = [str(args.library.parent)] + [p for p in os.environ.get("LD_LIBRARY_PATH", "").split(":") if p]
        env = dict(os.environ, LD_LIBRARY_PATH=":".join(paths))
        options = ["--open", "chat.screen", "--peer", "7770002"]
        if args.damage:
            env["LOOM_GPUI_DAMAGE"] = "1"
            options = []
        with (base / "telegram-stderr").open("wb") as log:
            app = sp.Popen([args.binary, "--root", root, "--sample", args.fixtures,
                            *options, "--day", "--size", "1200x780"],
                           cwd=args.binary.parent, env=env,
                           stdout=sp.DEVNULL, stderr=log)
        window = locate(app)
        maps = Path(f"/proc/{app.pid}/maps")
        state["library"] = library_path(maps.read_text(errors="replace"), expected)
        state["pid"] = app.pid
        time.sleep(6)
        state["window_size"] = window_size(window)
        if args.damage:
            damaged(app, window, out, state)
            library_path(maps.read_text(errors="replace"), expected)
            return
        capture(window, out / "chat.png")
        time.sleep(4)
        state["idle_chat"] = measure(app, window, True, 60)
        print("idle_chat", state["idle_chat"], flush=True)
        run("xdotool", "windowminimize", "--sync", window)
        time.sleep(4)
        state["idle_minimized"] = measure(app, window, False, 60)
        print("idle_minimized", state["idle_minimized"], flush=True)
        run("xdotool", "windowmap", "--sync", window)
        run("xdotool", "windowactivate", "--sync", window)
        time.sleep(2)
        width, height = window_size(window)
        if (width, height) != state["window_size"]:
            raise RuntimeError("Chat changed size after restore")
        # The plain sample chat's composer is centered in the bottom bar.
        run("xdotool", "mousemove", "--window", window, str(width * 2 // 3), str(height - 28))
        run("xdotool", "click", "1")
        time.sleep(1)
        focused = capture(window, out / "focused.png")
        state["typing"] = measure(app, window, True, 10,
                                  action=lambda: run("xdotool", "key", "--clearmodifiers", "x"))
        typed = capture(window, out / "typed.png")
        state["composer_changed_pixels"] = sum(abs(a - b) > 15 for a, b in zip(focused, typed))
        if not state["composer_changed_pixels"]:
            raise RuntimeError("No visible change in composer strip after keypress")
        library_path(maps.read_text(errors="replace"), expected)
    except Exception:
        log_path = base / "telegram-stderr"
        if log_path.is_file():
            with log_path.open("rb") as log:
                log.seek(max(0, os.fstat(log.fileno()).st_size - 8192))
                state["warnings"] = [line[:240] for line in log.read().decode(errors="replace").splitlines()
                                     if re.search("error|failed|fatal|missing|cannot|warning", line, re.I)][-6:]
        raise
    finally:
        for proc in (app, wm):
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except sp.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def report(out, state):
    (out / "result.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(state), flush=True)
    return 0 if state["ok"] else 1


def isolated(args, out):
    with tempfile.TemporaryDirectory(prefix="telegram-idle-") as folder:
        base = Path(folder).resolve()
        env = {k: os.environ[k] for k in ("PATH", "LD_LIBRARY_PATH") if k in os.environ}
        for key in ("HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "TMPDIR"):
            directory = base / key
            directory.mkdir(mode=0o700)
            env[key] = str(directory)
        env.update(LANG="C.UTF-8", GDK_BACKEND="x11", NO_AT_BRIDGE="1", LIBGL_ALWAYS_SOFTWARE="1",
                   XDG_SESSION_TYPE="x11")
        process = sp.Popen(["xvfb-run", "-a", "-s", "-screen 0 1440x960x24 -nolisten tcp",
                            "dbus-run-session", "--", sys.executable, "-u", "-B", Path(__file__).resolve(),
                            args.binary, args.fixtures, args.library, args.results, args.label, "--inner", *(["--damage"] if args.damage else [])],
                           env=env, start_new_session=True, cwd=base)
        try:
            code = process.wait(timeout=300)
        except sp.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            code = 124
        if not (out / "result.json").is_file():
            return report(out, dict(phase=args.label, ok=False, code=code, error="Private session failed or timed out"))
        return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "fixtures", "library", "results"):
        parser.add_argument(name, type=Path)
    parser.add_argument("label")
    parser.add_argument("--damage", action="store_true", help="separate, untimed offline chat list with damage marks")
    parser.add_argument("--inner", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not all(p.is_absolute() for p in (args.binary, args.fixtures, args.library, args.results)):
        parser.error("Use absolute paths")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.label):
        parser.error("Invalid run label")
    out = args.results / args.label
    if not args.inner:
        out.mkdir(parents=True, exist_ok=False)
    state = dict(phase=args.label, ok=False)
    try:
        if not args.binary.is_file() or not os.access(args.binary, os.X_OK) or not args.library.is_file():
            raise RuntimeError("Missing executable or library")
        if not args.fixtures.is_dir() or any(args.fixtures.iterdir()):
            raise RuntimeError("Expected an empty fixtures directory")
        if not args.inner:
            return isolated(args, out)
        if not Path.cwd().name.startswith("telegram-idle-") or Path(os.environ["TMPDIR"]) != Path.cwd() / "TMPDIR":
            raise RuntimeError("Missing isolated environment")
        session(args, out, state)
        state["ok"] = True
    except Exception as exc:
        state["error"] = str(exc)
    return report(out, state)


if __name__ == "__main__":
    sys.exit(main())
