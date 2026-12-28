"""Control and synthetic clipped-row removal in isolated Linux Telegram Debug."""
import argparse
import json
import math
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

MARK = "row-3435-observed "
FAIL = "row-3435-error "
FIELDS = {"clip", "full", "shown", "frame", "picture", "opacity"}
STAGES = {"arguments", "no-visible-seed", "ambiguous-seed", "surface", "changed-row", "pose",
          "merge", "draw", "encoding", "witness", "wrong-removal", "no-fade"}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify(data, clip, variant):
    check(type(data) is dict and set(data) == FIELDS and data["clip"] is clip, "wrong event")
    check(all(type(data[k]) in (int, float) and math.isfinite(data[k]) for k in FIELDS - {"clip"}), "non-numeric height")
    full, shown, frame, source = (data[k] for k in ("full", "shown", "frame", "picture"))
    check(12 <= full <= 780 and 0 < data["opacity"] <= 1, "invisible")
    check(0.40 < shown / full < 0.85 if clip else abs(shown - full) < 0.5, "wrong pose")
    check(abs(frame - shown) < 0.5, "wrong ghost frame")
    check(abs(source - (frame if variant == "base" else full)) < 0.5, "unexpected image scaling")


def decode(log, status, clip, variant):
    lines = log.decode("utf-8", errors="replace").splitlines()
    for line in lines:
        if FAIL in line:
            reason = line.split(FAIL, 1)[1]
            raise ValueError("probe failed at " + (reason if reason in STAGES else "unknown stage"))
    found = [line.split(MARK, 1)[1] for line in lines if MARK in line]
    check(status == 0 and len(found) == 1, f"client status {status}, events {len(found)}")
    data = json.loads(found[0])
    verify(data, clip, variant)
    return data


PHASE = b"row-3435-phase "
PHASES = ("armed", "poll", "candidate", "stable", "merging", "merged", "emitted", "detached")


def collected(log, status, clip, variant, witness):
    counts = {name: log.count(PHASE + name.encode() + b"\n") for name in PHASES}
    tag = "clip" if clip else "control"
    diagnostic = dict(mode=tag, rc=status, events=log.count(MARK.encode()), phases=counts,
                      errors=log.count(FAIL.encode()), witness=witness is not None,
                      account=b"OfflineAccountSeed: switched to the offline account" in log,
                      refused=b"chat.screen can't be opened" in log,
                      crash=any(s in log for s in (b"Fatal error:", b"Signal ", b"Segmentation fault",
                                                    b"Assertion failed", b"panicked at")))
    print("row3435-state", json.dumps(diagnostic, sort_keys=True), flush=True)
    if FAIL.encode() in log:
        return decode(log, status, clip, variant)
    check(status == 0 and not diagnostic["crash"] and not diagnostic["refused"], tag + ": client error")
    check(witness is not None and len(witness) < 1024 and witness.startswith(MARK.encode()) and
          witness.endswith(b"\n") and witness.count(b"\n") == 1, tag + ": missing or malformed witness")
    check(diagnostic["events"] <= 1, tag + ": duplicate event")
    data = decode(witness, status, clip, variant)
    if diagnostic["events"]:
        check(witness in log and decode(log, status, clip, variant) == data, tag + ": log and witness differ")
    return data


def observe(app, clip, variant):
    with TemporaryDirectory(prefix="row3435-", dir="/tmp") as temp:
        home = Path(temp)
        env = {"HOME": temp, "PATH": os.environ["PATH"], "LANG": "C.UTF-8", "XDG_RUNTIME_DIR": temp,
               "ROW3435": "clip" if clip else "control", "GDK_BACKEND": "x11", "LIBGL_ALWAYS_SOFTWARE": "1"}
        for name in ("cache", "data", "config"):
            (home / name).mkdir()
            env["XDG_" + name.upper() + "_HOME"] = str(home / name)
        for name in ("profile", "empty"):
            (home / name).mkdir()
        command = ["xvfb-run", "-a", "-s", "-screen 0 1440x960x24 -nolisten tcp", "dbus-run-session", "--",
                   str(app), "--root", temp + "/profile", "--sample", temp + "/empty", "--open", "chat.screen",
                   "--peer", "7770002", "--day", "--size", "1200x780"]
        p = subprocess.Popen(command, env=env, cwd=home, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            _, log = p.communicate(timeout=100)
        except BaseException:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait(timeout=5)
            raise
        witness = home / "observed3435"
        packet = None
        if os.path.lexists(witness):
            check(witness.resolve(strict=True) == witness and witness.is_file() and
                  witness.stat().st_nlink == 1 and witness.stat().st_size < 1024, "unexpected witness")
            packet = witness.read_bytes()
        return collected(log, p.returncode, clip, variant, packet)


def validate(result, variant):
    check(result["variant"] == variant and result["syntheticModelMerge"] is True, "wrong run")
    verify(result["control"], False, variant)
    verify(result["clip"], True, variant)
    check(abs(result["clip"]["full"] - result["control"]["full"]) < 0.5, "control geometry changed")


def run(variant, app, dest):
    check(sys.platform == "linux" and {name for _, name in socket.if_nameindex()} == {"lo"},
          "use a disposable Linux network namespace with only loopback")
    app = app.resolve(strict=True)
    check(not dest.exists() and dest.parent.is_dir() and app.is_file() and os.access(app, os.X_OK), "invalid input/output")
    result = {"variant": variant, "syntheticModelMerge": True,
              "control": observe(app, False, variant), "clip": observe(app, True, variant)}
    validate(result, variant)
    with dest.open("x", encoding="utf-8") as out:
        json.dump(result, out, sort_keys=True)
    print(json.dumps(result, sort_keys=True))


def compare(base, fixed):
    for variant, sample in (("base", base), ("fixed", fixed)):
        validate(sample, variant)
    a, b = base["clip"], fixed["clip"]
    check(abs(a["full"] - b["full"]) < 0.5, "different message geometry")
    check(abs(a["shown"] / a["full"] - b["shown"] / b["full"]) < 0.08, "different animation phase")
    check(a["picture"] < a["full"] - 0.5 and abs(b["picture"] - b["full"]) < 0.5, "no distinct source behavior")
    return {v: {k: row["clip"][k] for k in ("full", "shown", "frame", "picture")}
            for v, row in (("base", base), ("fixed", fixed))}


def selftest():
    direct = dict(clip=False, full=40, shown=40, frame=40, picture=40, opacity=0.8)
    sample = dict(direct, clip=True, shown=22, frame=22, picture=22)
    base = dict(variant="base", syntheticModelMerge=True, control=direct, clip=sample)
    fixed = dict(base, variant="fixed", clip=dict(sample, picture=40))
    compare(base, fixed)
    good = (MARK + json.dumps(sample) + "\n").encode()
    check(decode(good, 0, True, "base") == sample, "decode")
    failures = [lambda: decode(good + good, 0, True, "base"), lambda: decode(good, 1, True, "base"),
                lambda: decode(good + b"row-3435-error no-fade\n", 0, True, "base"),
                lambda: compare(base, dict(fixed, clip=sample)),
                lambda: compare(base, dict(fixed, clip=dict(sample, shown=32, frame=32, picture=40)))]
    for bad in (dict(clip=False), dict(full=22), dict(frame=4), dict(picture=40), dict(opacity=0), dict(shown=None)):
        failures.append(lambda change=bad: verify(dict(sample, **change), True, "base"))
    for test in failures:
        try:
            test()
        except ValueError:
            continue
        raise AssertionError("unexpected pass")
    print(f"synthetic validator only: both pairs accepted, {len(failures)} invalid cases rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("base", "fixed", "compare", "selftest"))
    parser.add_argument("paths", type=Path, nargs="*")
    args = parser.parse_args()
    if args.mode == "selftest":
        selftest()
    elif len(args.paths) != 2:
        parser.error("use base|fixed APP NEW_JSON or compare BASE_JSON FIXED_JSON")
    elif args.mode == "compare":
        print(json.dumps(compare(*(json.loads(path.read_text()) for path in args.paths)), sort_keys=True))
    else:
        run(args.mode, *args.paths)
