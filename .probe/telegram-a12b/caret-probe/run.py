"""Three fresh Linux sample composers per build. Use only inside an unprivileged, isolated net namespace."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import runpy
import signal
import struct
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
STAGE = runpy.run_path(str(HERE / "stage.py"))
require = STAGE["require"]
MODES = ("hit", "plain", "shift")
DRAFT = "abc x\nabc שלום def"
CORPUS = ("", DRAFT, "abc x\nabc שלוםq def", "abc x\nabc שלום qdef", "abc x\nabc שלוqם def", "abc qdef", "abc qם def")
MARK = b"probe3428-sample "
FIELDS = {"phase", "text", "head", "anchor", "start", "count", "lines", "x", "y", "model"}


def command(app, home, mode):
    require(mode in MODES, "unknown scenario")
    wait = ["--wait", "0.6"]
    args = [str(app), "--root", str(home / "profile"), "--sample", str(home / "empty"),
            "--open", "chat.screen", "--peer", "7770002", "--day", "--size", "1200x780", "--scale", "1",
            "--wait", "12", *wait, *wait, "--commit", DRAFT, *wait]
    # Start at the end of the second paragraph. No Ctrl mapping or hard-coded caret seed.
    for key in ("home", "up", "home", "right", "right", "right", "right"):
        args += ["--key", key]
    mod = "shift-" if mode == "shift" else ""
    args += [*wait, "--key", mod + "down", *wait]
    if mode != "hit":
        args += ["--key", mod + "right"]
    return [*args, *wait, "--commit", "q", *wait, "--shot", str(home / "end.png")]


def validate(mode, samples):
    require(mode in MODES and isinstance(samples, list) and len(samples) == 6, "missing or duplicate checkpoints")
    for phase, event in enumerate(samples, 1):
        require(type(event) is dict and set(event) == FIELDS and type(event["model"]) is bool, "unexpected event")
        require(all(type(event[k]) is int for k in FIELDS - {"x", "y", "model"}), "unexpected type")
        require(all(type(event[k]) in (float, int) and math.isfinite(event[k]) and abs(event[k]) < 5000
                    for k in ("x", "y")), "wrong caret geometry")
        require(event["phase"] == phase and 0 <= event["text"] < len(CORPUS), "wrong phase or text")
        text = CORPUS[event["text"]]
        a, h = event["anchor"], event["head"]
        require(0 <= min(a,h) <= max(a,h) <= len(text) and (event["start"], event["count"]) == (min(a,h), abs(a-h)),
                "inconsistent UTF-16 selection")
        require(event["lines"] == text.count("\n") + 1, "unexpected wrap")
    empty, draft, start, hit, step, result = samples
    require([e["text"] for e in samples[:5]] == [0,1,1,1,1] and draft["model"] and result["model"], "draft not synchronized")
    require(draft["head"] == draft["anchor"] == 18 and start["head"] == start["anchor"] == 4, "wrong start")
    require(hit["head"] == 14 and hit["anchor"] == (4 if mode == "shift" else 14), "wrong vertical selection")
    require(hit["y"] > start["y"] and abs(step["y"] - hit["y"]) < 0.51, "wrong destination row")
    require(step["head"] in ((14,) if mode == "hit" else (13,15)), "unexpected horizontal stop")
    require(step["anchor"] == (4 if mode == "shift" else step["head"]), "lost Shift anchor")
    shift_x = step["x"] - hit["x"]
    require(abs(shift_x) <= 0.51 if mode == "hit" else shift_x > 0.51, "inconsistent physical step")
    lo, n = step["start"], step["count"]
    require(CORPUS[result["text"]] == DRAFT[:lo] + "q" + DRAFT[lo+n:] and result["head"] == result["anchor"] == lo + 1,
            "marker or replacement does not match observed selection")
    return {"head": step["head"], "anchor": step["anchor"], "text": result["text"],
            "start_x": start["x"], "down_x": hit["x"], "last_x": step["x"]}


def decode(mode, log, report=False):
    samples = []
    for line in log.splitlines():
        if b"probe3428-failure " in line:
            reason = line.split(b"probe3428-failure ", 1)[1]
            if not re.fullmatch(rb"[0-9] (context|draft|focus|text|identity|format)", reason):
                reason = b"unknown"
            raise ValueError("composer hook " + reason.decode())
        if MARK in line:
            require(line.startswith(MARK) and len(line) < 500, "malformed checkpoint")
            item = json.loads(line[len(MARK):])
            if report:
                # Preserve measured column and offsets even when the font causes a different hit.
                require(type(item) is dict and set(item) == FIELDS and type(item["model"]) is bool
                        and all(type(item[k]) in (int, float) and math.isfinite(item[k]) and abs(item[k]) < 5000
                                for k in FIELDS - {"model"}) and len(samples) < 6, "unsafe telemetry")
                print("caret3428", mode, json.dumps(item, sort_keys=True), flush=True)
            samples.append(item)
    validate(mode, samples)
    return samples


def compare(left, right):
    for name, data in (("base", left), ("fixed", right)):
        require(data.get("syntheticComposer") is True and data["variant"] == name and data["client"] == STAGE["CLIENT"] and data["engine"] == STAGE["BASE"]
                and data["patch"] == (None if name == "base" else STAGE["PATCH"]), "wrong pair")
        require(set(data["observed"]) == set(MODES), "scenario coverage")
        require(all(re.fullmatch("[0-9a-f]{64}", data[k]) for k in ("app", "gpui", "driver", "stage")), "bad hash")
    require(left["app"] != right["app"] and all(left[k] == right[k] for k in ("gpui", "driver", "stage")), "different harness or invalid products")
    output = {}
    for mode in MODES:
        a, b = [validate(mode, data["observed"][mode]) for data in (left, right)]
        require(abs(a["start_x"] - b["start_x"]) <= 0.51 and a["down_x"] - a["start_x"] > 1
                and abs(b["down_x"] - b["start_x"]) <= 0.51, "no distinct vertical affinity")
        for src in (left, right):
            require(all(abs(src["observed"][mode][i][k] - src["observed"]["hit"][i][k]) <= 0.51
                        for i in (2,3) for k in ("x","y")), "inconsistent initial geometry")
        if mode == "hit":
            require(a["text"] == b["text"] == 2, "vertical control")
        else:
            require((a["head"], b["head"]) == (15,13), "wrong neighbor")
        output[mode] = {"base": a, "fixed": b}
    return output


def sha(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def private_env(home):
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LOCAL_PROBE_3428": "1",
           "LIBGL_ALWAYS_SOFTWARE": "1", "GDK_BACKEND": "x11", "XDG_RUNTIME_DIR": str(home)}
    for name in ("CACHE", "CONFIG", "DATA"):
        folder = home / name.lower()
        folder.mkdir()
        env["XDG_" + name + "_HOME"] = str(folder)
    for name in ("empty", "profile"):
        (home / name).mkdir()
    return env


def isolated():
    require(sys.platform == "linux" and sys.flags.isolated and os.getuid() == os.geteuid() > 0, "unprivileged Linux -I required")
    import resource
    import socket
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    require({n for _,n in socket.if_nameindex()} == {"lo"} and int(status["CapEff"],16) == 0
            and int(status["NoNewPrivs"]) == 1 and not {"DISPLAY","WAYLAND_DISPLAY","DBUS_SESSION_BUS_ADDRESS"} & os.environ.keys(),
            "need a private net namespace without host display, bus or privileges")
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))


def measure(app, mode):
    with TemporaryDirectory(prefix="bidi3428-", dir="/tmp") as tmp:
        home = Path(tmp)
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1440x960x24 -nolisten tcp", "dbus-run-session", "--", *command(app, home, mode)]
        proc = sp.Popen(cmd, cwd=tmp, env=private_env(home), stdin=sp.DEVNULL, stdout=sp.DEVNULL,
                        stderr=sp.PIPE, start_new_session=True)
        try:
            _, log = proc.communicate(timeout=125)
        except sp.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=5)
            raise ValueError("sample timeout " + mode) from None
        records = decode(mode, log, report=True)
        require(proc.returncode == 0, "incomplete sample " + mode)
        with (home / "end.png").open("rb") as image:
            first = image.read(24)
        require(first[:8] == b"\x89PNG\r\n\x1a\n" and first[12:16] == b"IHDR" and struct.unpack(">II", first[16:]) == (1200,780),
                "shot missing or wrong extent")
        return records


def run(variant, app, output):
    isolated()
    roots = [p for p in app.parents if p.parts[-3:] == ("packages", "TelegramHost", ".build")]
    require(len(roots) == 1, "expected original TelegramHost build")
    client = roots[0].parents[2]
    engine = client / STAGE["LOOM"]
    gpui = engine / "Devkit/gpui/target/release/libloom_gpui.so"
    require(variant in ("base", "fixed") and app.name == "Telegram" and app.is_relative_to(client / "packages/TelegramHost/.build")
            and not output.exists() and not output.is_relative_to(client), "need private output and built public client")
    for path in (app,gpui):
        require(path.is_file() and os.access(path, os.X_OK), "missing executable")
        with path.open("rb") as binary:
            header = binary.read(20)
        require(header[:6] == b"\x7fELF\x02\x01" and header[18:20] == b"\x3e\x00", "not a Linux x64 ELF")
    report = {"syntheticComposer": True, "variant": variant, "client": STAGE["CLIENT"], "engine": STAGE["BASE"],
              "patch": None if variant == "base" else STAGE["PATCH"], "app": sha(app), "gpui": sha(gpui),
              "driver": sha(Path(__file__)), "stage": sha(HERE / "stage.py"), "observed": {}}
    trace = sp.run(["/lib64/ld-linux-x86-64.so.2", "--list", app], env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
                   capture_output=True, text=True, timeout=25)
    linked = re.findall(r"(?m)^\s*(?:libloom_gpui\.so\s+=>\s+)?(/[^\n]+?/libloom_gpui\.so)\s+\(0x", trace.stdout)
    require(trace.returncode == 0 and len(linked) == 1 and sha(Path(linked[0])) == report["gpui"], "unverified linked GPUI")
    for mode in MODES:
        print("sample", variant, mode, flush=True)
        samples = measure(app, mode)
        report["observed"][mode] = samples
        print(json.dumps(validate(mode, samples), sort_keys=True), flush=True)
    require(sha(app) == report["app"] and sha(gpui) == sha(Path(linked[0])) == report["gpui"], "binary changed")
    with output.open("x", encoding="utf-8") as dst:
        json.dump(report, dst, sort_keys=True)


def selftest():
    import copy
    for mode in MODES:
        args = command("Telegram", Path("/tmp/a12"), mode)
        chunks = list(zip(args[10::2], args[11::2], strict=True))
        expected_keys = ["home", "up", "home", "right", "right", "right", "right"] + {
            "hit": ["down"], "plain": ["down", "right"], "shift": ["shift-down", "shift-right"]}[mode]
        require(args[9] == "--day" and args[-2] == "--shot" and [v for k,v in chunks if k == "--key"] == expected_keys
                and [v for k,v in chunks if k == "--commit"] == [DRAFT,"q"]
                and [v for k,v in chunks if k == "--wait"] == ["12"] + ["0.6"]*7, "invalid input plan")
    swift = (HERE / "Chat.swift.inc").read_bytes()
    require(hashlib.sha256(swift).hexdigest() == STAGE["SWIFT"] and
            all(json.dumps(t,ensure_ascii=False) in swift.decode() for t in CORPUS), "invalid Swift fixtures")

    def read(phase, text, head, anchor=None, x=25.5, y=2.0):
        if anchor is None:
            anchor = head
        return dict(phase=phase, text=CORPUS.index(text), head=head, anchor=anchor, start=min(head,anchor),
                    count=abs(head-anchor), lines=text.count("\n")+1, x=x, y=y, model=True)

    def reject(fn, *args):
        try:
            fn(*args)
        except ValueError:
            return 1
        raise AssertionError("unexpected pass")

    pair, failures = [], 0
    for variant in ("base", "fixed"):
        base = variant == "base"
        report = dict(syntheticComposer=True, variant=variant, client=STAGE["CLIENT"], engine=STAGE["BASE"],
                      patch=None if base else STAGE["PATCH"], app=("a" if base else "b")*64, gpui="1"*64,
                      driver="2"*64, stage="3"*64, observed={})
        for mode in MODES:
            head = 14 if mode == "hit" else 15 if base else 13
            anchor = 4 if mode == "shift" else head
            x = 54.6 if base else 25.5
            data = [read(1,"",0), read(2,DRAFT,18,y=19), read(3,DRAFT,4),
                    read(4,DRAFT,14,4 if mode=="shift" else 14,x,19),
                    read(5,DRAFT,head,anchor,x if mode=="hit" else x+7.2,19),
                    read(6,DRAFT[:anchor]+"q"+DRAFT[head:],anchor+1,y=2 if mode=="shift" else 19)]
            log = b"".join(MARK + json.dumps(row).encode() + b"\n" for row in data)
            report["observed"][mode] = decode(mode,log)
            failures += reject(decode, mode, log+log)
            failures += reject(decode, mode, log+b"probe3428-failure 1 focus\n")
            for i,patch in [(1,dict(model=False)), (2,dict(head=5)), (3,dict(lines=3)), (3,dict(y=2)),
                            (4,dict(anchor=0)), (4,dict(x=float("nan"))), (4,dict(x=0)), (5,dict(text=1)), (5,dict(model=False))]:
                altered = copy.deepcopy(data)
                altered[i].update(patch)
                failures += reject(validate,mode,altered)
        pair.append(report)
    compare(*pair)
    a,b = pair
    failures += reject(compare,a,dict(b,gpui="e"*64))
    failures += reject(compare,a,dict(b,app=a["app"]))
    failures += reject(compare,a,dict(b,observed=a["observed"]))
    print("Synthetic only: six accepted,", failures, "invalid records rejected.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("base", "fixed", "compare", "selftest"))
    p.add_argument("paths", nargs="*", type=Path)
    args = p.parse_args()
    if args.mode == "selftest" and not args.paths:
        selftest()
    elif len(args.paths) != 2:
        p.error("base|fixed APP OUT.json or compare BASE.json FIXED.json")
    elif args.mode == "compare":
        pair = [json.loads(path.read_text(encoding="utf-8")) for path in args.paths]
        print(json.dumps(compare(*pair), sort_keys=True))
    else:
        run(args.mode, *(path.resolve() for path in args.paths))
