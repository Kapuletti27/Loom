"""Verify direct button focus in a synthetic page mounted in Linux Debug Telegram."""
import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
from queue import Queue, Empty
import signal
import struct
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic

DOC = "settings.focusprobe"
ROUTES = ("forward", "back")
SIZE = (1440, 960)
BEFORE = {"route", "origin", "initial", "max", "y0", "viewport", "content", "count", "estimate", "aligned", "viewportFrame", "insetTop", "insetBottom"}
AFTER = BEFORE | {"geometry", "calls", "index", "immediate", "final", "ringHeight", "y1", "lastMax", "lastContent", "lastViewport"}
EVENTS = ("page-opens " + DOC, "focus-3433-before ", "focus-3433-after ", "focus-3433-result ",
          "page-shown ", "page-closed " + DOC, "page-end")


def check(condition, tag):
    if not condition:
        raise ValueError(tag)


def check_rows(rows):
    check(isinstance(rows, list) and 1 <= len(rows) <= 32 and
          all(type(v) is int and 0 <= v < 200 and v != 100 for v in rows) and rows == sorted(set(rows)),
          "bad sparse row window")


def verify_geometry(result, fixed):
    values = result["geometry"]
    check(type(values) is list and len(values) == 13 and
          all(type(x) in (float, int) and math.isfinite(x) and abs(x) <= 100000 for x in values),
          "invalid frame data")
    x, y, w, h, left, top, width, height, rx, ry, rw, rh, nominal = values
    check(min(w, h, width, height, rw, rh) > 0 and abs(nominal - 32) < 0.01, "wrong element dimensions")
    check(values[4:8] == result["viewportFrame"], "scroll frame changed after Tab")
    check(abs(width - 260) < 0.01 and abs(height - result["lastViewport"]) < 0.01
          and abs(rh - result["ringHeight"]) < 0.01,
          "inconsistent viewport or ring")
    lo, hi = max(x, left), min(x + w, left + width)
    up, down = max(y, top), min(y + h, top + height)
    check(hi > lo and down > up, "focused button outside the viewport")
    expected = (lo - 3, up - 3, hi - lo + 6, down - up + 6)
    check(all(abs(a - b) < 0.01 for a, b in zip((rx, ry, rw, rh), expected)), "wrong focus ring")
    check(abs(h - nominal) < 0.01 and abs(w - (hi - lo)) < 0.01, "scaled or horizontally clipped button")
    full = abs(h - (down - up)) < 0.01
    if fixed:
        check(full, "corrected button not fully revealed")
        inner_start = top + result["insetTop"]
        inner_end = top + height - result["insetBottom"]
        check(y >= inner_start - 0.01 and y + h <= inner_end + 0.01, "button inside a content inset")
    if full:
        check(abs(result["ringHeight"] - 38) < 0.5, "full ring not 38")
    else:
        # A partial baseline is a measured failure of the old reveal, not a full ring.
        check(not fixed and 6 < rh < 38, "invalid baseline clipping")
    return full


def verify(result, variant, route, before=False):
    check(isinstance(result, dict) and set(result) == (BEFORE if before else AFTER), "unexpected event fields")
    back, fixed = route == "back", variant == "fixed"
    edge = 199 if back else 0
    check(result["route"] == route and result["origin"] == ("after" if back else "before"), "wrong anchor")
    initial, span = result["initial"], result["max"]
    check_rows(initial)
    check(edge not in initial and (199 - edge) in initial, "target already built or opposite edge absent")
    for k in ["max", "y0", "content", "viewport", "estimate", "insetTop", "insetBottom"] + ([] if before else ["y1", "ringHeight", "lastMax", "lastContent", "lastViewport"]):
        check(type(result[k]) in (float, int) and math.isfinite(result[k]), "invalid geometry")
    viewport, content, estimate = (result[k] for k in ("viewport", "content", "estimate"))
    check(type(result["aligned"]) is bool and type(result["count"]) is int and result["count"] == 200, "bad setup")
    frame = result["viewportFrame"]
    check(type(frame) is list and len(frame) == 4 and frame[2:] == [260, viewport] and
          all(type(n) in (int, float) and math.isfinite(n) and abs(n) <= 100000 for n in frame), "initial frame")
    # The default modal header contributes 46 points to the first scroll.
    check(result["insetTop"] == 46 and result["insetBottom"] == 0, "different modal header")
    check(abs(viewport - 128) < 0.5 and 0 < estimate < 256 and span > 5000 and
          abs(content - viewport - span) < 0.5, f"initial geometry {viewport=} {content=} {span=} {estimate=}")
    check(abs(result["y0"] - (0 if back else span)) < 0.5, f"initial anchor {route=} {span=} y0={result['y0']}")
    if before:
        return
    end = result["lastMax"]
    check(end > 5000 and abs(result["lastViewport"] - viewport) < 0.5 and
          abs(result["lastContent"] - result["lastViewport"] - end) < 0.5, "final geometry")
    check_rows(result["immediate"])
    check_rows(result["final"])
    check(result["calls"] == [1, int(fixed), 1, int(fixed)] and all(type(x) is int for x in result["calls"]),
          "unexpected tab / takeKeyboard / focusControl / built counters")
    target = edge if fixed else initial[-1 if back else 0]
    check(result["index"] == target and type(result["index"]) is int, "wrong focus")
    check(result["immediate"] == (sorted(initial + [edge]) if fixed else initial), "unexpected realization")
    check(target in result["final"], "lost focused row")
    verify_geometry(result, fixed)
    if fixed:
        check(abs(result["y1"] - (end if back else 0)) < 0.5, "target not revealed")
    else:
        check(0 <= result["y1"] <= end and abs(result["y1"] - result["y0"]) <= 32 * 32, "baseline jumped")
        check(edge not in result["final"], "baseline realized target")


def compare(base, fixed):
    check(base["startup"] == fixed["startup"], "startup actions differ between builds")
    for route in ROUTES:
        a, b = base[route], fixed[route]
        verify(a, "base", route)
        verify(b, "fixed", route)
        check(all(a[k] == b[k] for k in BEFORE), "different initial conditions")
        check(a["index"] != b["index"], "focus did not change")


def screenshot(env, path, server):
    # Never consult an inherited DISPLAY. Only the X server started by run() below is used.
    check(server.poll() is None and env["DISPLAY"].startswith(":") and env["DISPLAY"][1:].isdigit(), "no local virtual display")
    sp.run(["import", "-window", "root", "-strip", "png:" + str(path)], env=env, check=True, timeout=4)
    check(server.poll() is None, "virtual display exited during capture")
    data = path.read_bytes()
    check(data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR" and
          struct.unpack(">II", data[16:24]) == SIZE, "wrong screenshot")
    return sha256(data).hexdigest()


def page_event(line, route, stage, startup):
    verb, _, payload = line.partition(" ")
    where = f"{route} stage={stage}"
    if verb == "page-action":
        key = sha256(payload.encode()).hexdigest()
        check(stage <= 0 and payload, f"page-action {where} sha256={key}")
        startup.append([stage, key])
        return stage
    for bad in ("page-refused", "page-crash", "page-effect"):
        check(verb != bad, f"{bad} {where} fixture={payload == DOC}")
    if stage == -1:
        ready = json.loads(payload) if verb == "page-ready" else None
        check(isinstance(ready, dict) and set(ready) == {"actions", "unavailable"}, f"expected page-ready {where}")
        return 0
    events = ("page-end",) if route == "control" else EVENTS
    check(stage < len(events), f"late event {where}")
    expected = events[stage]
    if expected.endswith(" "):
        check(verb + " " == expected and payload, f"expected {expected}{where}")
        if verb == "page-shown":
            check(json.loads(payload) == {}, f"unexpected page result {where}")
    else:
        check(line == expected, f"expected {expected} at {where}")
    return stage + 1


def probe(variant, app, route, folder, tmp, env, server):
    plan = tmp / "pages.jsonl"
    control = route == "control"
    plan.write_text("\n" if control else json.dumps({"id": DOC, "state": {"probe3433": route}}) + "\n")
    ack = tmp / "capture"
    env["TELEGRAM_3433_ACK"] = str(ack)
    cmd = ["dbus-run-session", "--", "stdbuf", "-oL", "-eL", str(app),
           "--root", str(tmp / "profile"), "--sample", str(tmp / "fixtures"), "--pages", str(plan),
           "--day", "--size", "1200x780"]
    pipe = Queue()
    stage, deadline, startup = -1, monotonic() + (40 if control else 150), []
    images, hashes, initial, observed = {}, {}, {}, {}
    proc = sp.Popen(cmd, cwd=tmp, env=env, stdout=sp.PIPE, stderr=sp.STDOUT, text=True,
                    encoding="utf-8", errors="replace", start_new_session=True)

    def consume():
        with proc.stdout:
            for line in proc.stdout:
                if "focus-3433-" in line or "page-" in line:
                    pipe.put(line.strip())
        pipe.put(None)

    Thread(target=consume, daemon=True).start()
    try:
        while True:
            try:
                line = pipe.get(timeout=max(0, deadline - monotonic()))
            except Empty:
                raise TimeoutError(f"{route} stalled at event {stage}") from None
            if line is None:
                break
            if line.startswith("focus-3433-error "):
                reason = line.split("focus-3433-error ", 1)[1]
                raise ValueError("host probe failed " + (reason if reason in {
                    "document", "anchor", "focus", "origin", "before-ack", "presentation changed", "dispatch",
                    "target", "geometry", "after-ack", "target changed"} else "unknown"))
            following = page_event(line, route, stage, startup)
            if stage in (1, 2, 3):
                payload = json.loads(line.split(EVENTS[stage], 1)[1])
                if stage == 2:
                    values = payload.get("geometry") if type(payload) is dict else None
                    if (type(values) is list and len(values) == 13 and all(
                            type(x) in (int, float) and math.isfinite(x) and abs(x) <= 100000 for x in values)):
                        print("measured-3433", variant, route, json.dumps(values), flush=True)
                verify(payload, variant, route, before=stage == 1)
                if stage == 2:
                    print("full-reveal-3433", variant, route, int(verify_geometry(payload, variant == "fixed")), flush=True)
                if stage == 1:
                    initial = payload
                elif stage == 2:
                    check(all(payload[k] == initial[k] for k in BEFORE), "changed anchor")
                    observed = payload
                else:
                    check(payload == observed, "changed result")
                if stage < 3:
                    label = "before" if stage == 1 else "after"
                    path = tmp / (route + "-" + label + ".png")
                    hashes[label] = screenshot(env, path, server)
                    images[label] = path
                    ack.with_suffix("." + label).touch(exist_ok=False)
            stage = following
        check(proc.wait(timeout=5) == 0 and stage == (1 if control else len(EVENTS)), f"incomplete {route} at event {stage}")
        if control:
            return None, {}, startup
        check(hashes["before"] != hashes["after"], "identical images")
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=5)
    for path in images.values():
        with (folder / path.name).open("xb") as output:
            output.write(path.read_bytes())
    return observed, hashes, startup


def run(variant, app, output):
    check(sys.platform == "linux", "Linux only")
    import select
    app = app.resolve(strict=True)
    check(app.is_file() and os.access(app, os.X_OK), "invalid Telegram binary")
    output = output.resolve()
    output.mkdir(exist_ok=False)
    result = {"variant": variant, "synthetic": True, "screenshots": {}}
    for route in (*ROUTES, "control"):
        if route == "control" and not result["startup"]:
            break
        with TemporaryDirectory(prefix="loom-3433-") as temp:
            tmp = Path(temp)
            env = {"HOME": temp, "PATH": os.environ["PATH"], "LANG": "C.UTF-8", "GDK_BACKEND": "x11",
                   "LIBGL_ALWAYS_SOFTWARE": "1", "XDG_RUNTIME_DIR": temp}
            for key in ("CACHE", "CONFIG", "DATA"):
                folder = tmp / key.lower()
                folder.mkdir()
                env["XDG_" + key + "_HOME"] = str(folder)
            for name in ("profile", "fixtures"):
                (tmp / name).mkdir()
            with sp.Popen(["Xvfb", "-displayfd", "1", "-nolisten", "tcp", "-screen", "0", "1440x960x24"],
                          cwd=tmp, env=env, stdout=sp.PIPE) as server:
                try:
                    check(select.select([server.stdout], [], [], 10)[0], "Xvfb timeout")
                    display = server.stdout.readline().strip().decode("ascii")
                    check(display.isdigit() and server.poll() is None, "Xvfb failed")
                    env["DISPLAY"] = ":" + display
                    data, hashes, startup = probe(variant, app, route, output, tmp, env, server)
                    check(result.setdefault("startup", startup) == startup, f"different startup in {route}")
                    if route != "control":
                        result[route], result["screenshots"][route] = data, hashes
                finally:
                    if server.poll() is None:
                        server.terminate()
                        try:
                            server.wait(timeout=5)
                        except sp.TimeoutExpired:
                            server.kill()
    with (output / "result.json").open("x") as report:
        json.dump(result, report, sort_keys=True)
    print(json.dumps(result, sort_keys=True))


def selftest():
    ready = 'page-ready {"actions":[],"unavailable":[]}'
    def replay(route, lines):
        stage, startup = -1, []
        for line in lines:
            stage = page_event(line, route, stage, startup)
        check(stage == (1 if route == "control" else len(EVENTS)), "missing page events")
        return startup

    start = ["page-action initial", ready, "page-action background"]
    doc = [tag + ("{}" if tag.endswith(" ") else "") for tag in EVENTS]
    control = replay("control", start + ["page-end"])
    check(control == replay("forward", start + doc), "control failed")
    check(control != replay("back", [ready] + doc), "lost startup")
    failures = 0
    for route, lines in [("control", start + doc), ("back", doc), ("back", start + doc[:-1]),
                         ("back", start + ["page-opens wrong"] + doc[1:]),
                         ("back", start + doc[:1] + ["log page-action extra"] + doc[1:]),
                         ("back", start + doc + ["page-action late"]), ("back", start + [ready] + doc),
                         ("back", start + [doc[0], doc[0]] + doc[1:]),
                         ("back", start + doc[:4] + ['page-shown {"answer":"failed"}'] + doc[5:])]:
        try:
            replay(route, lines)
        except ValueError:
            failures += 1
        else:
            raise AssertionError("invalid page transcript")
    for tag in ("page-action", "page-effect", "page-refused", "page-crash"):
        for stage in range(1 if tag == "page-action" else -1, len(EVENTS) + 1):
            try:
                page_event(tag + " bad", "forward", stage, [])
            except ValueError:
                failures += 1
            else:
                raise AssertionError((tag, stage))
    pair = {}
    for variant in ("base", "fixed"):
        pair[variant] = {"startup": control}
        for route in ROUTES:
            back, fixed = route == "back", variant == "fixed"
            rows = list(range(6) if back else range(194, 200))
            edge = 199 if back else 0
            y = 0 if back else 6318
            first = dict(route=route, origin="after" if back else "before", initial=rows, max=6318, y0=y, viewport=128, viewportFrame=[50, 73, 260, 128], insetTop=46, insetBottom=0, content=6446, count=200, estimate=32, aligned=False)
            verify(first, variant, route, True)
            top = 73 + (96 if back else 46)
            result = dict(first, index=edge if fixed else 5 if back else 194, calls=[1, int(fixed), 1, int(fixed)],
                          immediate=sorted(rows + [edge]) if fixed else rows, ringHeight=38,
                          geometry=[50, top, 260, 32, 50, 73, 260, 128, 47, top-3, 266, 38, 32],
                          final=[edge] if fixed else rows, y1=6318-y if fixed else y, lastMax=6318, lastContent=6446, lastViewport=128)
            pair[variant][route] = result
            verify(result, variant, route)
            variable = dict(result, content=8788, max=8660, y0=0 if back else 8660, estimate=44,
                            lastContent=8776, lastMax=8648, y1=(8648 if back else 0) if fixed else (0 if back else 8648))
            verify(variable, variant, route)
            partial = [50, 65, 260, 32, 50, 73, 260, 128, 47, 70, 266, 30, 32]
            cut = dict(result, geometry=partial, ringHeight=30)
            if not fixed:
                verify(cut, variant, route)
                check(not verify_geometry(cut, False), "partial ring called full")
            wrong = []
            for index in range(13):
                altered = result["geometry"].copy()
                altered[index] += 1
                wrong.append(dict(geometry=altered))
            wrong.extend([dict(geometry=partial, ringHeight=38), dict(geometry=partial[:-1]),
                          dict(geometry=None), dict(geometry=[True] * 13), dict(geometry=[float("nan")] * 13)])
            if fixed:
                wrong.append(cut)
                # A 38 point ring inside the outer bounds can still cover a hidden control.
                wrong.append(dict(geometry=[50, 118, 260, 32, 50, 73, 260, 128, 47, 115, 266, 38, 32]))
            for mutation in (*wrong, dict(count=201), dict(aligned=1), dict(estimate=float("nan")), dict(max=6317),
                             dict(content=6448), dict(viewport=64), dict(y0=y+1), dict(lastViewport=129),
                             dict(insetTop=0), dict(insetBottom=1), dict(insetTop=True),
                             dict(viewportFrame=[50, 74, 260, 128]), dict(viewportFrame=[50, 73]),
                             dict(lastContent=6444), dict(lastMax=float("inf")), dict(calls=[1, 1, 0, 1]), dict(index=100), dict(initial=rows + [edge]),
                             dict(immediate=[100]), dict(final=[]), dict(ringHeight=0), dict(y1=6318-result["y1"])):
                try:
                    verify(dict(result, **mutation), variant, route)
                except ValueError:
                    failures += 1
                else:
                    raise AssertionError(mutation)
    compare(**pair)
    try:
        compare(pair["base"], dict(pair["fixed"], startup=[]))
    except ValueError:
        failures += 1
    else:
        raise AssertionError("accepted unmatched startup")
    print(f"synthetic only: four paths accepted, {failures} invalid observations rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("selftest", "base", "fixed", "compare"))
    parser.add_argument("paths", nargs="*", type=Path)
    args = parser.parse_args()
    if args.mode == "selftest":
        selftest()
    elif len(args.paths) != 2:
        parser.error("use base|fixed APP OUTPUT, or compare BASE_DIR FIXED_DIR")
    elif args.mode == "compare":
        pair = [json.loads((folder / "result.json").read_text()) for folder in args.paths]
        for variant, data, folder in zip(("base", "fixed"), pair, args.paths):
            check(data["variant"] == variant and data["synthetic"] is True, "wrong report")
            for route in ROUTES:
                for label in ("before", "after"):
                    image = folder / (route + "-" + label + ".png")
                    check(sha256(image.read_bytes()).hexdigest() == data["screenshots"][route][label], "changed screenshot")
        compare(*pair)
        print(json.dumps({k: [item[k]["index"] for item in pair] for k in ROUTES}))
    else:
        run(args.mode, *args.paths)
