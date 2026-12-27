#!/usr/bin/env python3
"""Measure the full Linux Telegram Debug client on a private Xvfb display.

    python3 -B measure_idle.py ./Telegram evidence/base --loom BASE_SHA
    python3 -B measure_idle.py ./Telegram evidence/fix --loom FIX_SHA
    python3 -B measure_idle.py --compare evidence/base evidence/fix

Run both builds on the same worker with the same settings and an Openbox WM.
Only the GUI process is counted, including all its threads, excluding helpers.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


CLIENT = "2b6e39183a425415f214e026d0407a61963d3e8c"
PEER = "7770002"
SECONDS = 60
HZ = os.sysconf("SC_CLK_TCK")


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def run(*args, data=None):
    return subprocess.run(args, input=data, capture_output=True, timeout=20, check=True).stdout


def private_display():
    display = os.environ.get("DISPLAY", "")
    require(re.fullmatch(r":\d+(?:\.0)?", display), "need a local Xvfb display")
    server = display.split(".")[0].encode()
    for pid in run("pgrep", "-u", str(os.getuid()), "-x", "Xvfb").split():
        try:
            args = Path("/proc", pid.decode(), "cmdline").read_bytes().split(b"\0")
        except FileNotFoundError:
            continue
        if server in args[1:]:
            return
    raise RuntimeError("display does not belong to the runner's Xvfb")


def parse_stat(raw):
    # The executable's comm can itself contain spaces and closing parentheses.
    fields = raw.rsplit(") ", 1)[1].split()
    require(fields[0] not in ("Z", "X", "T", "t"), "Telegram exited or stopped")
    return int(fields[19]), int(fields[11]), int(fields[12])


def reading(app):
    require(app.poll() is None, "Telegram terminated during measurement")
    proc = Path("/proc", str(app.pid))
    require((proc / "exe").samefile(app.args[0]), "unexpected process image")
    birth, user, system = parse_stat((proc / "stat").read_text())
    return time.monotonic_ns(), birth, user, system


def summarize(start, end):
    elapsed = (end[0] - start[0]) / 1e9
    require(SECONDS <= elapsed <= SECONDS + 5, "incomplete or delayed idle interval")
    require(start[1] == end[1], "Telegram PID was reused")
    user, system = end[2] - start[2], end[3] - start[3]
    require(min(user, system) >= 0, "non-monotonic CPU counters")
    return {"wall_seconds": elapsed, "utime_ticks": user, "stime_ticks": system,
            "cpu_percent_one_core": round(100 * (user + system) / HZ / elapsed, 5)}


def window_state(app, wid, minimized):
    require(app.poll() is None and int(run("xdotool", "getwindowpid", wid)) == app.pid,
            "window lost or belongs to a different process")
    props = run("xprop", "-id", wid, "WM_STATE", "_NET_WM_STATE")
    info = run("xwininfo", "-id", wid)
    iconic = b"window state: Iconic" in props or b"_NET_WM_STATE_HIDDEN" in props
    visible = b"Map State: IsViewable" in info
    if minimized:
        return iconic and not visible and b"Map State: IsUn" in info
    return visible and not iconic and run("xdotool", "getwindowfocus").strip() == wid.encode()


def wait_window(app):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        require(app.poll() is None, "Telegram failed to start")
        try:
            for wid in run("xdotool", "search", "--onlyvisible", "--pid", str(app.pid)).decode().split():
                if run("xdotool", "getwindowname", wid).startswith(b"Telegram"):
                    run("xdotool", "windowactivate", "--sync", wid)
                    if window_state(app, wid, False):
                        return wid
        except subprocess.CalledProcessError:
            pass
        time.sleep(1)
    raise RuntimeError("no focused Telegram window")


def matches_chat(header, body):
    def compact(s):
        return re.sub(r"[^a-z0-9]", "", s.lower())
    content = compact(body)
    return "alicecooper" in compact(header) and any(
        s in content for s in ("quarterlyreportpdf", "labtunemedialab", "exampleorgtrip",
                               "tripwithcode", "thealbumison", "code4815"))


def capture_chat(app, wid):
    require(window_state(app, wid, False), "sample is not in the foreground")
    png = run("import", "-window", wid, "-depth", "8", "-strip", "png24:-")
    width, height = map(int, run("identify", "-format", "%w %h", "png:-", data=png).split())
    require(width >= 900 and height >= 500, "unexpected sample geometry")
    # OCR of the conversation pane only. The sidebar also lists Alice and a preview.
    def ocr(x, y, bottom, psm):
        region = f"{width - x}x{bottom - y}+{x}+{y}"
        gray = run("convert", "png:-", "-crop", region, "+repage", "-resize", "200%",
                   "-colorspace", "Gray", "png:-", data=png)
        return run("tesseract", "stdin", "stdout", "-l", "eng", "--psm", psm,
                   data=gray).decode(errors="replace")
    title = ocr(width // 4, 0, (height + 7) // 8, "6")
    messages = ocr(width // 4, height // 8, height, "11")
    if matches_chat(title, messages):
        return [width, height]
    raise RuntimeError("offline peer header and seeded message not both visible")


def measure(app, wid, minimized):
    # Keep rendering, window activation and screenshot/OCR work out of the interval.
    time.sleep(10)
    require(window_state(app, wid, minimized), "wrong initial window state")
    start = reading(app)
    for second in range(5, SECONDS + 1, 5):
        time.sleep(max(0, second - (time.monotonic_ns() - start[0]) / 1e9))
        require(window_state(app, wid, minimized), "window state changed during measurement")
    return summarize(start, reading(app))


def observe(executable, out, loom):
    private_display()
    require(executable.name == "Telegram" and executable.is_file(), "expected Telegram executable")
    require(re.fullmatch(r"[a-f0-9]{40}", loom), "provide the exact Loom revision")
    out.mkdir(parents=True, exist_ok=False)
    with executable.open("rb") as binary:
        digest = hashlib.file_digest(binary, "sha256").hexdigest()
    with tempfile.TemporaryDirectory(prefix="telegram-idle-3576-") as tmp:
        home = Path(tmp)
        profile, fixtures = home / "profile", home / "empty"
        profile.mkdir()
        fixtures.mkdir()
        (home / "runtime").mkdir(mode=0o700)
        env = {k: v for k, v in os.environ.items() if k in {
            "PATH", "DISPLAY", "XAUTHORITY", "LD_LIBRARY_PATH", "LIBGL_ALWAYS_SOFTWARE",
            "GDK_BACKEND", "XDG_SESSION_TYPE"
        }}
        env.update(HOME=tmp, TG_ISOLATED_PROFILE=home.name, XDG_RUNTIME_DIR=str(home / "runtime"),
                   XDG_CONFIG_HOME=str(home / "config"), XDG_CACHE_HOME=str(home / "cache"),
                   XDG_DATA_HOME=str(home / "data"), XDG_STATE_HOME=str(home / "state"), LANG="C.UTF-8")
        command = [str(executable), "--root", str(profile), "--sample", str(fixtures),
                   "--open", "chat.screen", "--peer", PEER, "--day", "--size", "1200x780"]
        app = subprocess.Popen(command, cwd=executable.parent, env=env,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            wid = wait_window(app)
            time.sleep(15)
            for attempt in range(4):
                try:
                    size = capture_chat(app, wid)
                    break
                except RuntimeError:
                    if attempt == 3:
                        raise
                    time.sleep(5)
            visible = measure(app, wid, False)
            require(capture_chat(app, wid) == size, "sample geometry changed")
            run("xdotool", "windowminimize", wid)
            hidden = measure(app, wid, True)
        finally:
            if app.poll() is None:
                app.terminate()
                try:
                    app.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    app.kill()
                    app.wait()
    conditions = dict(client=CLIENT, peer=PEER, size=size, clock_ticks_per_second=HZ,
                      kernel=os.uname().release, cpus=os.cpu_count(), job=os.getenv("GITHUB_JOB"),
                      run=os.getenv("GITHUB_RUN_ID"), attempt=os.getenv("GITHUB_RUN_ATTEMPT"),
                      runner=os.getenv("RUNNER_NAME"),
                      software_gl=os.getenv("LIBGL_ALWAYS_SOFTWARE"))
    record = dict(conditions=conditions, loom=loom, binary_sha256=digest,
                  scope="Telegram GUI process only", visible=visible, minimized=hidden)
    (out / "idle.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def compare(before, after):
    require(before["conditions"] == after["conditions"], "inconsistent measurement settings")
    require(before["loom"] != after["loom"] and before["binary_sha256"] != after["binary_sha256"],
            "expected two distinct revisions and binaries")
    return {state: round(after[state]["cpu_percent_one_core"] - before[state]["cpu_percent_one_core"], 5)
            for state in ("visible", "minimized")}


def verified_observation(folder, version):
    record = json.loads((folder / "idle.json").read_text())
    conditions = record["conditions"]
    lines = (folder / "versions.txt").read_text().splitlines()
    def pin(name, value):
        matches = [line for line in lines if line.startswith(name + "=")]
        require(matches == [name + "=" + value], "mismatched " + name)
    require(version == record["loom"] and re.fullmatch(r"[a-f0-9]{40}", version), "wrong Loom version")
    require(conditions["client"] == CLIENT == os.environ["SOURCE"], "wrong client")
    require(conditions["peer"] == PEER and record["scope"] == "Telegram GUI process only", "wrong scope")
    require(conditions["clock_ticks_per_second"] == HZ, "wrong tick rate")
    for k, variable in (("run", "GITHUB_RUN_ID"), ("job", "GITHUB_JOB"), ("attempt", "GITHUB_RUN_ATTEMPT"), ("runner", "RUNNER_NAME")):
        require(conditions[k] and conditions[k] == os.environ[variable], "different " + k)
    pin("client", CLIENT)
    pin("loom", version)
    pin("original_gitlink", os.environ["GITLINK"])
    pin("ios_mirror", os.environ["IOS"])
    pin("idle_exit", "0")
    pin("plain_sha256", record["binary_sha256"])
    require(re.fullmatch("[a-f0-9]{64}", record["binary_sha256"]), "missing fingerprint")
    for label in ("visible", "minimized"):
        sample = record[label]
        elapsed = sample["wall_seconds"]
        user, system = sample["utime_ticks"], sample["stime_ticks"]
        require(all(type(v) is int and v >= 0 for v in (user, system)), "bad CPU ticks")
        require(SECONDS <= elapsed <= SECONDS + 5, "invalid interval")
        require(round(100 * (user + system) / HZ / elapsed, 5) == sample["cpu_percent_one_core"],
                "inconsistent CPU accounting")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--loom")
    options.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    os.environ["LC_ALL"] = "C.UTF-8"
    if args.compare:
        before = verified_observation(args.first, os.environ["BASE"])
        after = verified_observation(args.second, os.environ["CANDIDATE"])
        report = {"candidate_minus_baseline_cpu_percentage_points": compare(before, after)}
    else:
        report = observe(args.first.resolve(), args.second, args.loom)
        report = {k: report[k] for k in ("visible", "minimized")}
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, RuntimeError, TypeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit("idle observation failed (" + type(error).__name__ + ")")
