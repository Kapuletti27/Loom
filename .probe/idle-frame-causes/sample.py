"""Measure only the one disposable Telegram process in a separate offline X session."""
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys
import tempfile
import time

PERIOD = 60
WINDOWS = 1
STEP = 10
PEER = "7770002"
MARK = b"offline-history-7770002"
PHASES = ("visible", "minimized")
LIST = b"offline-list-16"
LABELS = ("reference", "chat", "list")


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def put(path, data):
    with path.open("xb") as f:
        f.write(json.dumps(data, sort_keys=True, separators=(",", ":")).encode())


def isolated(inside=False):
    import resource
    import socket
    require(sys.platform == "linux" and sys.flags.isolated and os.getuid() == os.geteuid() > 0, "Linux runner required")
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    require({name for _, name in socket.if_nameindex()} == {"lo"} and int(status["CapEff"], 16) == 0
            and int(status["NoNewPrivs"]) == 1 and "WAYLAND_DISPLAY" not in os.environ, "require offline and unprivileged")
    if inside:
        require(re.fullmatch(r":\d+(\.0)?", os.environ.get("DISPLAY", "")) and "DBUS_SESSION_BUS_ADDRESS" in os.environ,
                "require dedicated display and bus")
    else:
        require(not {"DISPLAY", "DBUS_SESSION_BUS_ADDRESS"} & os.environ.keys(), "unexpected desktop")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def private_env(home, label):
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LOOM_OFFLINE_IDLE": "1",
           "GPUI_RENDERER": "cpu", "GPUI_SAMPLE_ARM": label, "LIBGL_ALWAYS_SOFTWARE": "1", "GDK_BACKEND": "x11", "XDG_RUNTIME_DIR": str(home)}
    if label != "reference":
        env["TG_SAMPLE_COSTS"] = "1"
    if label == "list":
        env.update(TG_OFFLINE_SEED_CHATS="16", TG_OFFLINE_SEED_ONLINE="0")
    for name in ("CACHE", "CONFIG", "DATA"):
        folder = home / name.lower()
        folder.mkdir()
        env["XDG_" + name + "_HOME"] = str(folder)
    for name in ("empty", "profile"):
        (home / name).mkdir()
    return env


def command(app, home, label):
    if label == "list":
        return [str(app), "--root", str(home / "profile"), "--sample", str(home / "empty"),
                "--day", "--size", "1200x780", "--scale", "1"]
    return [str(app), "--root", str(home / "profile"), "--sample", str(home / "empty"),
            "--open", "chat.screen", "--peer", PEER, "--day", "--size", "1200x780", "--scale", "1"]


def run(*args, optional=False):
    result = sp.run(args, stdout=sp.PIPE, stderr=sp.DEVNULL, stdin=sp.DEVNULL, timeout=9)
    require(not result.returncode or optional, "display tool " + args[0])
    return result.stdout if not result.returncode else b""


def check_app(app, pid):
    require(app.poll() is None and app.pid == pid, "Telegram exited")


def window_state(info, wm, visible):
    match = re.search(rb"Map State:\s+(\w+)", info)
    require(match, "map state missing")
    mapped = match[1].lower()
    hidden = b"_NET_WM_STATE_HIDDEN" in wm or b"window state: iconic" in wm.lower()
    if visible:
        require(mapped == b"isviewable" and not hidden, "inactive chat")
    else:
        require(mapped in (b"isunmapped", b"isunviewable") and hidden, "no minimized window")
    width, height = (int(re.search(key + rb":\s+(\d+)", info)[1]) for key in (b"Width", b"Height"))
    require(700 <= width <= 1440 and 400 <= height <= 960, "window size")
    return width, height


def state(window, visible):
    info = run("xwininfo", "-id", window)
    wm = run("xprop", "-id", window, "WM_STATE", "_NET_WM_STATE")
    shape = window_state(info, wm, visible)
    if visible:
        require(run("xdotool", "getactivewindow").strip() == window.encode(), "lost active chat")
    return shape


def locate(app, home, label):
    name, wanted = ("list-ready", LIST) if label == "list" else ("chat-ready", MARK)
    end = time.monotonic() + 73
    while time.monotonic() < end:
        check_app(app, app.pid)
        marker = home / name
        if marker.is_file() and marker.read_bytes() == wanted:
            for option, value in (("--pid", str(app.pid)), ("--class", "Telegram|gpui"), ("--name", "Telegram")):
                found = run("xdotool", "search", "--onlyvisible", option, value, optional=True)
                for wid in found.decode().split():
                    require(wid.isdecimal(), "invalid id")
                    pid = run("xdotool", "getwindowpid", wid, optional=True).strip()
                    if pid and pid not in (b"0", str(app.pid).encode()):
                        continue
                    geom = run("xdotool", "getwindowgeometry", "--shell", wid, optional=True)
                    size = dict(re.findall(rb"(WIDTH|HEIGHT)=(\d+)", geom))
                    if int(size.get(b"WIDTH", 0)) >= 700 and int(size.get(b"HEIGHT", 0)) >= 400:
                        run("xdotool", "windowactivate", "--sync", wid)
                        run("xdotool", "mousemove", "1438", "958")
                        return wid, "pid" if pid == str(app.pid).encode() else "private-display"
        time.sleep(0.4)
    raise ValueError("missing profile marker or window")


def pixels(window):
    width, height = state(window, True)
    raw = run("import", "-silent", "-window", window, "-depth", "8", "gray:-")
    require(len(raw) == width * height and max(raw) - min(raw) > 32, "incomplete image")
    return digest(raw)


def fields(raw):
    # The executable name may contain parentheses. The trailing tokens start at field 3.
    f = raw.rsplit(b") ", 1)[1].split()
    require(f[0] not in (b"Z", b"X", b"x") and len(f) >= 22, "unusable process")
    return tuple(int(f[i]) for i in (11, 12, 13, 14, 17, 19, 21))


def sample(process):
    stat = fields((process / "stat").read_bytes())
    total = Path("/proc/stat").read_bytes().splitlines()[0].split()
    require(total[0] == b"cpu" and len(total) >= 9, "host accounting")
    ticks = [int(v) for v in total[1:9]]
    return [time.monotonic_ns(), *stat, sum(ticks), ticks[3] + ticks[4]]


def analyze(data, hz):
    require(type(hz) is int and 0 < hz <= 10000, "clock rate")
    require(len(data) == WINDOWS * PERIOD // STEP + 1, "duration")
    for i, row in enumerate(data):
        require(len(row) == 10 and all(type(n) is int and n >= 0 for n in row), "invalid sample")
        require(row[5] >= 1 and row[7] > 0 and row[6] == data[0][6], "lost process")
        if i:
            last = data[i-1]
            require(8 < (row[0] - last[0]) / 1e9 < 12, "sample jitter")
            require(all(row[k] >= last[k] for k in (1,2,3,4,8,9)), "ticks reversed")
            require(0 <= row[9] - last[9] <= row[8] - last[8] and row[8] > last[8], "host ticks")
    def span(a, b):
        seconds = (b[0] - a[0]) / 1e9
        own = b[1] - a[1] + b[2] - a[2]
        waited = b[3] - a[3] + b[4] - a[4]
        host = 100 * (1 - (b[9] - a[9]) / (b[8] - a[8]))
        return [round(seconds, 5), own, waited, round(100 * own / (hz * seconds), 6), round(host, 3)]
    per = PERIOD // STEP
    minutes = [span(data[i*per], data[(i+1)*per]) for i in range(WINDOWS)]
    require(all(59.5 <= m[0] <= 60.5 for m in minutes), "minute length")
    whole = span(data[0], data[-1])
    require(abs(whole[0] - WINDOWS * PERIOD) < .5, "whole length")
    return {"all": whole, "minutes": minutes, "thread_range": [min(r[5] for r in data), max(r[5] for r in data)]}


NAMES = (
    "callback", "run_next", "draw", "present", "render_cpu",
    "advance", "restage", "stage", "swift_frame", "turn",
    "settle", "queue_frame", "follow", "await_frame", "display",
    "pending_change", "pending_solo", "pending_pace", "pending_link", "pending_wake",
    "early_wake", "scene_look", "scene_turn", "forced", "dirty",
    "high_rate", "has_animation", "next_callbacks", "n_rects", "n_pixels",
    "no_damage", "count_paths", "count_shadows", "count_quads", "count_glyphs",
    "count_images", "overlap", "partial", "frame_requests", "ticker",
    "callback_us", "run_next_us", "draw_us", "present_us", "render_cpu_us",
    "advance_us", "restage_us", "stage_us", "swift_frame_us", "turn_us",
    "settle_us", "callback_thread_us", "run_next_thread_us", "draw_thread_us", "present_thread_us",
    "render_cpu_thread_us", "advance_thread_us", "restage_thread_us", "stage_thread_us", "swift_frame_thread_us",
    "turn_thread_us", "settle_thread_us",
)


def threads(process):
    live = {}
    for item in (process / "task").iterdir():
        try:
            info = fields((item / "stat").read_bytes())
        except (FileNotFoundError, ProcessLookupError, ValueError):
            continue
        live[(item.name, info[5])] = info[0] + info[1]
    require(any(tid == process.name for tid, _ in live), "main thread disappeared")
    return live


def thread_costs(intervals, leader):
    require(len(intervals) == WINDOWS * PERIOD // STEP + 1, "missing thread sample")
    costs = {}
    for a, b in zip(intervals, intervals[1:]):
        for key in a.keys() & b.keys():
            require(b[key] >= a[key], "thread ticks reversed")
            costs[key] = costs.get(key, 0) + b[key] - a[key]
    stable = [key for key in costs if key[0] == leader]
    require(len(stable) == 1 and all(stable[0] in row for row in intervals), "unstable main thread")
    main = costs.pop(stable[0])
    # Threads that exit between adjacent snapshots are omitted for that period.
    return {"main_ticks": main, "worker_ticks": sum(costs.values()),
            "top_worker_ticks": sorted(costs.values(), reverse=True)[:5]}


def read_totals(raw, enabled):
    prefix = b"TG_SAMPLE_TOTAL "
    lines = [line for line in raw.split(b"\n")[:-1] if line.startswith(prefix)]
    require(bool(lines) == enabled, "unexpected counter mode")
    if not lines:
        return None
    row = lines[-1][len(prefix):]
    require(re.fullmatch(rb"\[[0-9]+(, [0-9]+)*\]", row), "invalid counters")
    values = json.loads(row)
    require(len(values) == len(NAMES) and all(x < 2**64 for x in values), "counter width")
    require(values[4] >= 1 and values[7] >= 1 and values[8] >= 1, "missing renderer or frame marker")
    return [len(lines), *values]


def profile_delta(rows, enabled):
    require(len(rows) == WINDOWS * PERIOD // STEP + 1, "missing profile snapshot")
    if not enabled:
        require(all(row is None for row in rows), "reference tracing enabled")
        return {}
    for row in rows:
        require(len(row) == len(NAMES) + 1 and all(type(x) is int and 0 <= x < 2**64 for x in row),
                "bad counter set")
    for left, right in zip(rows, rows[1:]):
        require(STEP - 2 <= right[0] - left[0] <= STEP + 2, "counter interval")
        require(all(x <= y for x, y in zip(left, right)), "counters reversed")
    span = [y - x for x, y in zip(rows[0], rows[-1])]
    require(abs(span[0] - WINDOWS * PERIOD) <= 3, "short profile")
    return dict(zip(("reports", *NAMES), span))

def measure(app, path, window, label, phase, hz, trace):
    process = Path("/proc") / str(app.pid)
    visible = phase == PHASES[0]
    wait = time.monotonic() + 9
    while True:
        try:
            size = state(window, visible)
            break
        except ValueError:
            if time.monotonic() >= wait:
                raise
            time.sleep(.2)
    stamp = pixels(window) if visible else None
    time.sleep(15)
    samples, costs, usage = [], [], []
    for i in range(WINDOWS * PERIOD // STEP + 1):
        if i:
            time.sleep(max(0., (samples[0][0] - time.monotonic_ns()) / 1e9 + STEP * i))
        check_app(app, int(process.name))
        require((process / "exe").resolve() == path.resolve(), "executable changed")
        samples.append(sample(process))
        usage.append(threads(process))
        costs.append(read_totals(trace.read_bytes(), label != "reference"))
        require(size == state(window, visible), "window changed")
    result = analyze(samples, hz)
    print("idle-part", label, phase, json.dumps(result, separators=(",", ":")), flush=True)
    return {"samples": samples, "summary": result, "size": list(size), "frame": stamp, "verified": len(samples) + 1,
            "series": costs, "counters": profile_delta(costs, label != "reference"),
            "threads": thread_costs(usage, process.name)}


def stop(child):
    if child is not None and child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=6)
        except sp.TimeoutExpired:
            child.kill()
            child.wait(timeout=6)


def inside(path, label):
    isolated(True)
    home = Path(os.environ["HOME"]).resolve(strict=True)
    require(home == Path.cwd() and home.parent == Path("/tmp") and home.name.startswith("rest-"), "unexpected profile")
    require(os.environ.get("LOOM_OFFLINE_IDLE") == "1" and label in LABELS, "diagnostic only")
    require(path.name == "Telegram" and path.is_file() and path.is_absolute(), "unexpected app")
    hidden = dict(stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    wm = sp.Popen(["openbox", "--sm-disable"], **hidden)
    app = None
    try:
        for _ in range(80):
            if b"window id #" in run("xprop", "-root", "_NET_SUPPORTING_WM_CHECK", optional=True):
                break
            time.sleep(.1)
        else:
            raise ValueError("Openbox did not start")
        trace = home / "sample.trace"
        with trace.open("xb") as file:
            app = sp.Popen(command(path, home, label), **{**hidden, "stderr":file})
        window, matching = locate(app, home, label)
        hz = os.sysconf("SC_CLK_TCK")
        result = {"label": label, "hz": hz, "match": matching, "peer": None if label == "list" else PEER, "phases": {}}
        for phase in PHASES:
            if phase == PHASES[1]:
                run("xdotool", "windowminimize", window)
            result["phases"][phase] = measure(app, path, window, label, phase, hz, trace)
        marker, proof = ("list-ready", LIST) if label == "list" else ("chat-ready", MARK)
        require((home / marker).read_bytes() == proof and wm.poll() is None, "lost session")
        check_app(app, app.pid)
        validate(result, label)
        put(home / "timing.json", result)
    finally:
        stop(app)
        stop(wm)


def validate(result, label):
    require(label in LABELS and set(result) == {"label","hz","match","peer","phases"}
            and result["label"] == label and result["peer"] == (None if label == "list" else PEER), "unknown result")
    require(result["match"] in ("pid", "private-display") and set(result["phases"]) == set(PHASES), "wrong session")
    chat, mini = (result["phases"][key] for key in PHASES)
    require(re.fullmatch("[a-f0-9]{64}", chat["frame"]) and mini["frame"] is None, "bad window evidence")
    require(chat["size"] == mini["size"] and 700 <= chat["size"][0] <= 1440 and 400 <= chat["size"][1] <= 960, "chat size")
    for phase in (chat, mini):
        require(phase["summary"] == analyze(phase["samples"], result["hz"])
                and phase["verified"] == len(phase["samples"]) + 1, "altered summary")
        require(phase["counters"] == profile_delta(phase["series"], label != "reference"), "altered counters")
        info = phase["threads"]
        require(set(info) == {"main_ticks", "worker_ticks", "top_worker_ticks"} and
                all(type(t) is int and t >= 0 for t in [info["main_ticks"], info["worker_ticks"], *info["top_worker_ticks"]])
                and sum(info["top_worker_ticks"]) <= info["worker_ticks"] and len(info["top_worker_ticks"]) <= 5,
                "bad thread counters")
    previous, next_sample = chat["samples"][-1], mini["samples"][0]
    require(previous[6] == next_sample[6] and next_sample[0] - previous[0] >= 14_000_000_000, "bad session order")
    require(all(next_sample[i] >= previous[i] for i in (1, 2, 3, 4)), "counter reset")


def launch(path, label, target):
    isolated()
    require(label in LABELS and not target.exists() and target.name == label + ".json", "bad destination")
    with tempfile.TemporaryDirectory(prefix="rest-", dir="/tmp") as tmp:
        home = Path(tmp).resolve(strict=True)
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1440x960x24 -nolisten tcp", "dbus-run-session", "--",
               "/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()), "session", str(path), label]
        machine = sp.Popen(cmd, cwd=home, env=private_env(home, label), start_new_session=True,
                           stdin=sp.DEVNULL, stderr=sp.PIPE, stdout=sp.PIPE)
        try:
            stdout, stderr = machine.communicate(timeout=267)
        except sp.TimeoutExpired:
            try:
                os.killpg(machine.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            machine.wait(timeout=8)
            raise ValueError("private sample timeout") from None
        if machine.returncode:
            tail = re.findall(rb"(?:ValueError|TimeoutExpired|FileNotFoundError|PermissionError): ([A-Za-z0-9 _.-]{1,74})", stderr)
            print("private-session-error", label, machine.returncode, digest(stderr),
                  tail[-1].decode() if tail else "see runner state", flush=True)
            raise ValueError("sample process failed")
        result = json.loads((home / "timing.json").read_bytes())
        require(stdout.count(b"idle-part ") == 2, "partial window data")
        validate(result, label)
        put(target, result)


def selftest():
    def reject(f, *args):
        try:
            f(*args)
        except (ValueError, IndexError, TypeError, AttributeError):
            return
        raise ValueError("accepted invalid sample")
    row = [1] * len(NAMES)
    line = b"TG_SAMPLE_TOTAL " + json.dumps(row).encode() + b"\n"
    require(read_totals(b"startup\n" + line + line[:-1], True) == [1, *row], "partial report")
    require(read_totals(b"startup\n", False) is None, "reference counter")
    for bad in (b"", line[:-1], b"TG_SAMPLE_TOTAL [2]\n", line.replace(b"1", b"-1"), line.replace(b"1", b"0")):
        reject(read_totals, bad, True)
    reject(read_totals, line, False)
    series = [[i*10+1, *[100+i for _ in NAMES]] for i in range(7)]
    require(profile_delta(series, True)["swift_frame"] == 6, "counter delta")
    for k, v in ((0, 9), (4, 99), (5, 9000)):
        bad = [r[:] for r in series]
        bad[3][k] = v
        reject(profile_delta, bad, True)
    reject(profile_delta, series, False)
    reject(profile_delta, series[:-1], True)
    live = [{("tg", 5): i*2, ("w", 8): i*3, ("temp", i): i*7} for i in range(7)]
    tt = thread_costs(live, "tg")
    require(tt == {"main_ticks":12, "worker_ticks":18, "top_worker_ticks":[18]}, "thread deltas")
    reject(thread_costs, live, "temp")
    reject(thread_costs, live[::-1], "tg")
    reject(thread_costs, live, "other")
    home = Path("/tmp/test")
    arg = command(Path("/app/Telegram"), home, "list")
    require(arg[1:7] == ["--root", str(home/"profile"), "--sample", str(home/"empty"), "--day", "--size"]
            and "--production" not in arg, "sample command")

    require(command(Path("/app/Telegram"), home, "chat")[5:9] == ["--open","chat.screen","--peer",PEER], "wrong chat")
    nums = b"11 (Telegram) 2) S " + b" ".join(str(i).encode() for i in range(4, 41))
    require(fields(nums) == (14, 15, 16, 17, 20, 22, 24), "proc fields")
    reject(fields, nums.replace(b") S ", b") Z "))
    info = b"Width: 1200\nHeight: 780\nMap State: IsViewable"
    mini = info.replace(b"IsViewable", b"IsUnMapped")
    require(window_state(info, b"normal", True) == (1200,780), "normal")
    require(window_state(mini, b"window state: Iconic", False) == (1200,780), "iconic")
    require(window_state(mini, b"_NET_WM_STATE_HIDDEN", False) == (1200,780), "hidden")
    for bad in [(info,b"normal",False), (info,b"_NET_WM_STATE_HIDDEN",True), (mini,b"",False), (mini,b"",True)]:
        reject(window_state, *bad)
    series = [[i * 10_000_000_000, i*4,i,0,0,40,9999,8000,i*4000,i*3000] for i in range(7)]
    out = analyze(series, 100)
    require(out["all"] == [60,30,0,.5,25] and out["minutes"] == [[60,30,0,.5,25]], "CPU units")
    for k, value in ((0,1),(1,0),(3,-2),(5,0),(6,0),(7,0),(8,4),(9,9999999)):
        bad = [row[:] for row in series]
        bad[4][k] = value
        reject(analyze, bad, 100)
    reject(analyze, series[:-1], 100)
    reject(analyze, series, 0)
    case = {"label":"reference", "peer":PEER, "hz":100, "match":"pid", "phases":{}}
    for i, name in enumerate(PHASES):
        data = [row[:] for row in series]
        for row in data:
            for k in (0,1,2,8,9):
                row[k] += i*(series[-1][k] + (16_000_000_000 if k == 0 else 1))
        case["phases"][name] = {"samples":data,"summary":analyze(data,100),"size":[1200,780],
                                "frame":None if i else "d"*64,"verified":8, "threads":tt,
                                "series":[None]*7, "counters":{}}
    validate(case, "reference")
    reject(validate, case, "chat")
    for key, value in (("frame","c"*64),("size",[800,500]),("verified",7),("summary",{})):
        bad = json.loads(json.dumps(case))
        bad["phases"]["minimized"][key] = value
        reject(validate, bad, "reference")


if __name__ == "__main__":
    selftest()
    if len(sys.argv) == 4 and sys.argv[1] == "session":
        inside(Path(sys.argv[2]), sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == "sample":
        launch(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    elif sys.argv[1:] != ["selftest"]:
        raise SystemExit(2)
