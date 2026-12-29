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
PHASES = ("chat", "minimized")
LIST = b"offline-list-16"
LABELS = ("before", "after", "pairs")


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
    if label == "pairs":
        env.update(TG_OFFLINE_SEED_CHATS="16", TG_OFFLINE_SEED_ONLINE="0")
    for name in ("CACHE", "CONFIG", "DATA"):
        folder = home / name.lower()
        folder.mkdir()
        env["XDG_" + name + "_HOME"] = str(folder)
    for name in ("empty", "profile"):
        (home / name).mkdir()
    return env


def command(app, home, label):
    if label == "pairs":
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
    name, wanted = ("list-ready", LIST) if label == "pairs" else ("chat-ready", MARK)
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


def measure(app, path, window, label, phase, hz):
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
    samples = []
    for i in range(WINDOWS * PERIOD // STEP + 1):
        if i:
            time.sleep(max(0., (samples[0][0] - time.monotonic_ns()) / 1e9 + STEP * i))
        check_app(app, int(process.name))
        require((process / "exe").resolve() == path.resolve(), "executable changed")
        samples.append(sample(process))
        require(size == state(window, visible), "window changed")
    result = analyze(samples, hz)
    print("idle-part", label, phase, json.dumps(result, separators=(",", ":")), flush=True)
    return {"samples": samples, "summary": result, "size": list(size), "frame": stamp, "verified": len(samples) + 1}


def stop(child):
    if child is not None and child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=6)
        except sp.TimeoutExpired:
            child.kill()
            child.wait(timeout=6)


def events(raw, end=True):
    require(len(raw) <= 40 << 20, "oversized private trace")
    lines = re.findall(rb"GPUI_DRAW ((?:[0-9]+ ){12}[0-9]+)\r?\n", raw)
    if end:
        require(0 < len(lines) == raw.count(b"GPUI_DRAW ") < 25000, "incomplete or invalid CPU trace")
    rows = [tuple(map(int, line.split())) for line in lines]
    for i, r in enumerate(rows):
        n, w, h, age, p, q, old, new, t, u, first, last, diff = r
        require(n == i and 0 < w <= 1600 and 0 < h <= 1000 and 0 <= age <= 16, "invalid frame")
        require(0 <= p <= q <= 8 and 0 <= new <= old <= w*h and bool(old) == bool(p)
                and bool(new) == bool(q), "incorrect coverage")
        require(diff == 0 and t > 0 and u > 0 and first == (n.bit_count() & 1)
                and last in (0, 1), "invalid comparison")
    return rows


def costs(rows):
    from statistics import median
    summary = dict(n=len(rows), px0=sum(r[6] for r in rows), px1=sum(r[7] for r in rows),
                   ns0=sum(r[8] for r in rows), ns1=sum(r[9] for r in rows))
    if rows:
        summary.update(med0_ns=median(r[8] for r in rows), med1_ns=median(r[9] for r in rows),
                       paired_pct=round(100*median(1-r[9]/r[8] for r in rows), 2),
                       wins=sum(r[8] > r[9] for r in rows))
    return summary


def describe(rows):
    changed = [r for r in rows if r[7] < r[6]]
    return dict(all=costs(rows), affected=costs(changed), order0=costs([r for r in changed if not r[10]]),
                order1=costs([r for r in changed if r[10]]))


def exercise(app, window, path, trace):
    width, height = state(window, True)
    initial = pixels(window)
    cuts = []

    def move(x, y):
        run("xdotool", "mousemove", "--window", window, str(x), str(y))

    def key(name):
        run("xdotool", "key", "--delay", "20", name)

    def wait_until(now):
        time.sleep(max(0, now - time.monotonic()))

    def mark(name):
        check_app(app, app.pid)
        require(state(window, True) == (width, height), "window moved")
        raw = trace.read_bytes()
        cuts.append((name, len(events(raw, end=False)), raw.count(b"GPUI_ROW\n")))

    def ride(wheel, index, pointer):
        y = height // 2
        move(172, y)
        run("xdotool", "click", "--delay", "45", wheel)
        start = time.monotonic()
        # Move the highlight during the hold, fade and hidden parts of an ordinary scroll.
        for n in range(18):
            wait_until(start + .54 + n*.064)
            if pointer:
                move(163, 128 + ((n + 2*index) % 7)*min(70, (height - 155)//7))
            else:
                key("Down" if (n+index) % 2 == 0 else "Up")
        wait_until(start + 1.94)

    mark("start")
    for _ in range(5):
        key("Down")
        time.sleep(.12)
    time.sleep(1.5)
    mark("arrow_control")
    for group, count in (("keys", 10), ("hover", 4)):
        for j in range(count):
            ride("5" if j % 2 == 0 else "4", j, group == "hover")
            mark(group + str(j))
    for i in range(4):
        key("Next" if i%2 == 0 else "Prior")
        now = time.monotonic()
        for n in range(14):
            wait_until(now + .76 + .060*n)
            key("Up" if (n+i)%2 == 0 else "Down")
        wait_until(now + 2.05)
        mark("page" + str(i))
    move(width-36, height-54)
    time.sleep(1.55)
    current = pixels(window)
    check_app(app, app.pid)
    require((Path("/proc")/str(app.pid)/"exe").resolve() == path.resolve(), "unexpected process")
    raw = trace.read_bytes()
    rows = events(raw)
    cuts.append(("end", len(rows), raw.count(b"GPUI_ROW\n")))
    return report(rows, cuts, (width, height), initial != current)


def report(rows, cuts, size, changed):
    require(bool(rows) and bool(cuts) and cuts[-1][1] == len(rows), "missing frames")
    previous = highlights = 0
    groups = {}
    for label, n, count in cuts:
        require(label not in groups and previous <= n <= len(rows) and count >= highlights, "invalid slice")
        part = rows[previous:n]
        new = [r for r in part if r[7] < r[6]]
        groups[label] = [n - previous, count - highlights, len(new), sum(x[6] for x in new),
                         sum(x[7] for x in new), sum(x[8] for x in new), sum(x[9] for x in new)]
        previous, highlights = n, count
    case = [r for r in rows if r[6] > r[7]]
    require(sum(x[2] for x in groups.values()) == len(case), "incorrect total")
    return dict(window=size, changed=changed, highlights=highlights, ages=sorted({r[3] for r in rows}),
                raster_matches=len(rows), draw=describe(rows), segments=groups,
                examples=[list(r) for r in case[:96]])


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
        if label == "pairs":
            time.sleep(2)
            result = exercise(app, window, path, trace)
            require((home / "list-ready").read_bytes() == LIST and wm.poll() is None, "lost sample")
            put(home / "timing.json", result)
            return
        result = {"label": label, "hz": hz, "match": matching, "peer": PEER, "phases": {}}
        for phase in PHASES:
            if phase == PHASES[1]:
                run("xdotool", "windowminimize", window)
            result["phases"][phase] = measure(app, path, window, label, phase, hz)
        require((home / "chat-ready").read_bytes() == MARK and wm.poll() is None, "lost session")
        check_app(app, app.pid)
        require((b"GPUI_ARM 1" if label == "before" else b"GPUI_ARM 2") in trace.read_bytes(), "wrong renderer")
        validate(result, label)
        put(home / "timing.json", result)
    finally:
        stop(app)
        stop(wm)


def validate(result, label):
    require(label in ("before", "after") and set(result) == {"label","hz","match","peer","phases"}
            and result["label"] == label and result["peer"] == PEER, "unknown result")
    require(result["match"] in ("pid", "private-display") and set(result["phases"]) == set(PHASES), "wrong session")
    chat, mini = (result["phases"][key] for key in PHASES)
    require(re.fullmatch("[a-f0-9]{64}", chat["frame"]) and mini["frame"] is None, "bad window evidence")
    require(chat["size"] == mini["size"] and 700 <= chat["size"][0] <= 1440 and 400 <= chat["size"][1] <= 960, "chat size")
    for phase in (chat, mini):
        require(phase["summary"] == analyze(phase["samples"], result["hz"])
                and phase["verified"] == len(phase["samples"]) + 1, "altered summary")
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
        if label == "pairs":
            require(result["raster_matches"] == result["draw"]["all"]["n"] > 0, "incomplete trace")
        else:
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
    a = b"GPUI_DRAW 0 1200 780 1 1 3 124000 26917 123400 42300 0 1 0\n"
    b = b"GPUI_DRAW 1 1200 780 1 0 0 0 0 1000 1100 1 1 0\n"
    c = b"GPUI_DRAW 2 1200 780 1 1 2 140000 26000 133400 47300 1 1 0\n"
    raw = a + b + b"GPUI_ROW\n" + c
    out = report(events(raw), [("start", 1, 0), ("end", 3, 1)], [1200,780], True)
    require(out["draw"]["affected"]["wins"] == 2 and out["draw"]["order0"]["n"] == 1 and
            out["draw"]["order1"]["px1"] == 26000 and out["draw"]["all"]["ns0"] == 257800
            and out["segments"]["end"] == [2,1,1,140000,26000,133400,47300], "bad summary")
    require(len(events(a + b[:-1], False)) == 1, "unexpected partial row")
    for bad in [b"", a+a, a+c, b, a+b[:-1], a.replace(b" 1 0\n", b" 1 6\n"),
                a.replace(b" 1 3 ", b" 2 1 "), a.replace(b"26917", b"200000"), a.replace(b" 1 3 ", b" 1 9 "),
                a.replace(b"123400", b"0"), b"GPUI_DRAW ?\n"+a]:
        reject(events, bad)
    reject(report, events(raw), [("bad",1,1)], [1000,700], True)
    reject(report, events(raw), [("a",2,0),("b",1,1),("c",3,2)], [1200,780], False)
    home = Path("/tmp/test")
    arg = command(Path("/app/Telegram"), home, "pairs")
    require(arg[1:7] == ["--root", str(home/"profile"), "--sample", str(home/"empty"), "--day", "--size"]
            and "--production" not in arg, "sample command")


    require(command(Path("/app/Telegram"), home, "after")[5:9] == ["--open","chat.screen","--peer",PEER], "wrong chat")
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
    case = {"label":"before", "peer":PEER, "hz":100, "match":"pid", "phases":{}}
    for i, name in enumerate(PHASES):
        data = [row[:] for row in series]
        for row in data:
            for k in (0,1,2,8,9):
                row[k] += i*(series[-1][k] + (16_000_000_000 if k == 0 else 1))
        case["phases"][name] = {"samples":data,"summary":analyze(data,100),"size":[1200,780],
                                "frame":None if i else "d"*64,"verified":8}
    validate(case, "before")
    reject(validate, case, "after")
    for key, value in (("frame","c"*64),("size",[800,500]),("verified",7),("summary",{})):
        bad = json.loads(json.dumps(case))
        bad["phases"]["minimized"][key] = value
        reject(validate, bad, "before")


if __name__ == "__main__":
    selftest()
    if len(sys.argv) == 4 and sys.argv[1] == "session":
        inside(Path(sys.argv[2]), sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == "sample":
        launch(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    elif sys.argv[1:] != ["selftest"]:
        raise SystemExit(2)
