"""Compare one pinned Windows release with its matching story-ring change."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = "4a8888988ff66bd3ca4a4fcd712f42c84d1cb8e6"
FLAT_BASE = "b760c7b38441ba4652ed603e7a03bd7e643774ec"
FLAT_INPUTS = {
    "Devkit/desktop/Sources/LoomDesktop/Painter.swift": "2c49474e3ebd6b36bc169112224dc14dda8786c3",
    "Devkit/desktop/Sources/LoomDesktop/StoryRing.swift": "4ae4715e2b590b9b477d88c95b08fced0ef909b0",
    "Devkit/desktop/Sources/LoomDesktop/Vector.swift": "42c1ce7a2f26c01fb9143d3b79964f3432984f52",
    "Devkit/desktop/Tests/LoomDesktopTests/StoryRingPaintTests.swift": "c6e6867adedf8aee35ec1577464c86cc8689baf1",
    "tools/arena/arena": "ade4f50abc2d09fa1444bd986874254d198a4e97",
    "tools/arena/records.json": "53ad89afcd3f17a9ab7d5605b6b06978ba72a513",
}
BENCHES = ("chatlist-animated-rows", "stories-collapse")
TRACKS = ("cycles", "memory", "settled-memory", "time")
RUNS = 5
CHANGED = {"Sources/LoomDesktop/"+x+".swift" for x in ("Painter","StoryRing","Vector")}
CHANGED.add("Tests/LoomDesktopTests/StoryRingPaintTests.swift")
APP = Path("Devkit/desktop/dist/LoomDesktop")

def emit(*parts):
    # A redirected Windows console can use cp1252 even when Swift logs are UTF-8.
    # Only escape the console preview. Never alter the saved log or the result.
    message = " ".join(map(str, parts))
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(message.encode(encoding, "backslashreplace").decode(encoding), flush=True)

def run(*args, cwd, env=None, capture=False, timeout=3000, log_path=None):
    emit("+", *args)
    if log_path is not None:
        # Write as the compiler runs, so even an interrupted build leaves evidence.
        with log_path.open("wb") as stream:
            try:
                out = subprocess.run(args, cwd=cwd, env=env, stdout=stream,
                                     stderr=subprocess.STDOUT, timeout=timeout)
            except (subprocess.TimeoutExpired, OSError) as error:
                stream.write(f"\n{error}\n".encode("utf-8"))
                raise
        log = log_path.read_text(encoding="utf-8", errors="replace")
        emit(log[-2500:])
        out.check_returncode()
        return log
    out = subprocess.run(args, cwd=cwd, env=env, stdout=subprocess.PIPE if capture else None,
                         stderr=subprocess.STDOUT if capture else None, timeout=timeout)
    log = (out.stdout or b"").decode("utf-8", errors="replace").strip()
    if out.returncode and capture:
        emit(log)
    out.check_returncode()
    return log

def git(root, *args):
    return run("git", *args, cwd=root, capture=True)

def check_flat_inputs(root):
    for name, expected in FLAT_INPUTS.items():
        data = (root / name).read_bytes().replace(b"\r\n", b"\n")
        blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if blob != expected:
            raise RuntimeError(f"Unexpected source or Arena version: {name}")

def local_patch(source, directory):
    target = directory / source.name
    with target.open("xb") as stream:
        stream.write(source.read_bytes().replace(b"\r\n", b"\n"))
    return target

def apply_change(tree, patch):
    git(tree, "apply", "--check", str(patch))
    git(tree, "apply", str(patch))
    git(tree, "diff", "--check")
    if set(git(tree, "diff", "--name-only").splitlines()) != {"Devkit/desktop/"+x for x in CHANGED}:
        raise RuntimeError("Unexpected files changed")
    if git(tree, "ls-files", "--others", "--exclude-standard"):
        raise RuntimeError("Unexpected new files")

def preflight(root):
    """Exercise the flat patch in a disposable copy, without compiling or altering the input."""
    check_flat_inputs(root)
    with tempfile.TemporaryDirectory(prefix="ring-check-") as folder:
        patch = local_patch(HERE / "story-ring-flat.patch", Path(folder))
        tree = Path(folder) / "snapshot"
        for name in FLAT_INPUTS:
            (tree/name).parent.mkdir(parents=True, exist_ok=True)
            (tree/name).write_bytes((root/name).read_bytes().replace(b"\r\n", b"\n"))
        git(tree, "init", "-q")
        git(tree, "config", "core.autocrlf", "false")
        git(tree, "add", "--", "Devkit", "tools")
        tests = tree / "Devkit/desktop/Tests/LoomDesktopTests/StoryRingPaintTests.swift"
        def cases():
            return set(re.findall(r"func (test\w+)\(", tests.read_text(encoding="utf-8")))
        before = cases()
        apply_change(tree, patch)
        after = cases()
        if len(before) != 5 or len(after) != 10 or not before < after:
            raise RuntimeError("Unexpected StoryRingPaintTests coverage")
        git(tree, "apply", "--reverse", str(patch))
        check_flat_inputs(tree)
        git(tree, "diff", "--exit-code")
        apply_change(tree, patch)
        print("Patch applies twice and reverses cleanly. 5 / 10 test definitions, no Swift execution.")

def swift_tests(desktop, env, log_path):
    # Swift 6.2.3 asserts in IRGenDebugInfo on Windows with -enable-testing.
    # Omit debug info only for the tests. Arena uses the packaged release.
    log = run("swift", "test", "-c", "release", "-Xswiftc", "-enable-testing",
              "-debug-info-format", "none", "-Xswiftc", "-use-ld=lld",
              "--filter", "StoryRingPaintTests", cwd=desktop, env=env,
              timeout=5400, log_path=log_path)
    cases = (desktop/"Tests/LoomDesktopTests/StoryRingPaintTests.swift").read_text(encoding="utf-8")
    expected = set(re.findall(r"func (test\w+)\(", cases))
    passed = set(re.findall(r"Test Case [^\n]*?\b(test\w+)\b[^\n]*?\bpassed\b", log))
    if not expected or expected - passed:
        raise RuntimeError(f"Swift test cases not confirmed: {sorted(expected - passed)}")

def shoot(app, out, label, scene=None):
    from PIL import Image
    values = {}
    for mode in ("Day", "Night"):
        path = out / f"{label}-{mode}.png"
        run(app/"LoomDesktop.exe", scene or HERE/"rings.loom", "--theme", mode, "--shot", path,cwd=app,timeout=120)
        with Image.open(path) as image:
            rgba = image.convert("RGBA")
            if len(rgba.getcolors(1<<20) or [0]*100) < 32:
                raise RuntimeError("Empty or invalid screenshot")
            values[mode] = [*image.size,hashlib.sha256(rgba.tobytes()).hexdigest()]
    if values["Day"] == values["Night"]:
        raise RuntimeError("Theme switch had no effect")
    return values

def samples(values, count, allow_zero=False):
    return (isinstance(values, list) and len(values) == count and
            all(type(v) in (int, float) and math.isfinite(v) and
                (v >= 0 if allow_zero else v > 0) for v in values))

def check_report(report, expected):
    if report.get("platform") != "windows" or report.get("commit") != expected:
        raise RuntimeError("Wrong platform or revision")
    counts = {}
    for name in BENCHES:
        row = report.get("benches", {}).get(name, {})
        if row.get("failed") != {} or row.get("unread") or row.get("busy"):
            raise RuntimeError(f"Incomplete results for {name}")
        tracks = row.get("tracks", {})
        # A desktop duel runs ABBA, then optionally repeats it for a regression.
        count = len(tracks.get("settled-memory", {}).get("batches", []))
        if count not in (2, 4) or not samples(row.get("growth"), count * RUNS, allow_zero=True):
            raise RuntimeError(f"Incomplete settled-memory or growth samples for {name}")
        counts[name] = count
        for metric in TRACKS:
            for field in (("batches", "p95") if metric == "time" else ("batches",)):
                batches = tracks.get(metric, {}).get(field)
                if not isinstance(batches, list) or len(batches) != count or not all(
                        samples(batch, RUNS) for batch in batches):
                    raise RuntimeError(f"Incomplete {metric} {field} for {name}")
    return counts

def valid_summary(value):
    return (isinstance(value, dict)
            and samples([value.get("median"), value.get("p95")], 2)
            and samples([value.get("noise")], 1, allow_zero=True))

def check_verdict(result, revisions):
    """Return whether #541 won cycles locally. Arena passed covers all rounds."""
    if (not isinstance(result, dict) or type(result.get("schema")) is not int or result["schema"] != 1
            or result.get("repository") != "TelegramMessenger/Loom"
            or result.get("platform") != "windows"
            or any(result.get(k) != v for k, v in revisions.items())):
        raise RuntimeError("Arena verdict belongs to a different comparison")
    if result.get("worse") != [] or result.get("gates") != []:
        raise RuntimeError("Missing checks, regression or failed Arena gate")
    pending = {(bench, track) for bench in BENCHES for track in TRACKS}
    if not isinstance(result.get("rows"), list):
        raise RuntimeError("Missing Arena rows")
    wins = []
    for row in result["rows"]:
        if (not isinstance(row, dict) or row.get("other") is not False
                or row.get("bench") not in BENCHES or row.get("track") not in TRACKS
                or (row["bench"], row["track"]) not in pending
                or row.get("result") not in ("same", "once", "win")
                or not valid_summary(row.get("before")) or not valid_summary(row.get("after"))):
            raise RuntimeError("Unexpected or incomplete Arena row")
        pending.remove((row["bench"], row["track"]))
        before, after = row["before"], row["after"]
        gain, noise = row.get("gain"), row.get("noise")
        if (type(gain) not in (int, float) or not math.isclose(gain, 1 - after["median"] / before["median"])
                or type(noise) not in (int, float) or noise != max(before["noise"], after["noise"])):
            raise RuntimeError("Inconsistent Arena measurements")
        if row["result"] == "win":
            # Arena adds 'again' only when the second measurement did not win.
            if "again" in row:
                raise RuntimeError("A failed repeat cannot be a win")
            # For time, Arena uses separate tail batches. On the other tracks
            # it uses the raw batch noise, rounded to four places in the JSON.
            if row["track"] != "time":
                tail = after["p95"] / before["p95"] - 1
                if tail > max(0.05, noise + 0.00005) + 1e-12:
                    raise RuntimeError("Winning p95 exceeds Arena's noise allowance")
            # compare() can find an improvement on a track without a record.
            if (gain < max(0.03, noise) or "record" not in row
                    or any(type(row.get(key)) is not int or row[key] < 1 for key in ("round", "points"))):
                raise RuntimeError("Invalid Arena improvement")
            if row["record"] is not None:
                if not valid_summary(row["record"]):
                    raise RuntimeError("Invalid Arena record")
                wins.append(row)
        elif "record" in row:
            raise RuntimeError("Unexpected record on a non-winning Arena row")
    if pending or result.get("wins") != wins or result.get("passed") is not bool(wins):
        raise RuntimeError("Arena verdict does not match the recorded wins")
    target = next((row for row in wins if row["bench"] == BENCHES[0] and row["track"] == "cycles"), None)
    if target:
        status = (f"provisional Arena result ({target['gain']:.2%} fewer cycles). "
                  "Arena does not export the raw confirmation samples")
    else:
        status = "only other rounds won" if wins else "no confirmed win"
    print(f"#541 {BENCHES[0]} / cycles: {status}.", flush=True)
    return target is not None

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preflight", type=Path, help="Check the flat patch against a source snapshot")
    mode.add_argument("--flat", action="store_true", help="Run the comparison at the pinned b760c7b3 revision")
    args = parser.parse_args()
    if args.preflight:
        preflight(args.preflight.resolve())
        return
    revision = FLAT_BASE if args.flat else BASE
    repo = Path.cwd().resolve()
    out = repo/"evidence"
    out.mkdir(exist_ok=False)
    root = Path(tempfile.mkdtemp(prefix="loom541-", dir=os.environ["RUNNER_TEMP"])).resolve()
    patch = local_patch(HERE / ("story-ring-flat.patch" if args.flat else "story-ring.patch"), root)
    env = dict(os.environ, CARGO_TARGET_DIR=str(root/"cargo"), PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    env.pop("LOOM_DESKTOP", None)
    env.pop("LOOM_HOST_LIBRARY", None)
    env.pop("LOOM_PLATFORM_SERVICES", None)
    bash = shutil.which("bash", path=str(Path(os.environ["ProgramFiles"])/"Git"/"bin"))
    if not bash:
        raise RuntimeError("Git Bash not found")
    before, after = root/"base", root/"head"
    for tree in (before, after):
        git(repo, "-c", "core.autocrlf=false", "worktree", "add","--detach",str(tree),revision)
    if args.flat:
        check_flat_inputs(before)
        check_flat_inputs(after)
    apply_change(after, patch)
    (out/"inputs.json").write_text(json.dumps({
        "base": revision, "change": patch.name, "patch_sha256": hashlib.sha256(patch.read_bytes()).hexdigest(),
        "judge": git(before, "rev-parse", "HEAD:tools/arena/arena"),
        "records": git(before, "rev-parse", "HEAD:tools/arena/records.json")
    }, indent=2))
    git(after,"add","--","Devkit/desktop")
    git(after,"-c","user.name=Local comparison","-c","user.email=comparison@localhost","commit","-m","Apply story ring experiment for measurement only")
    revisions = {t.name:git(t,"rev-parse","HEAD") for t in (before,after)}
    (out/"versions.json").write_text(json.dumps(revisions,indent=2))
    shots = {}
    binaries = []
    for tree in (before,after):
        desktop = tree/"Devkit/desktop"
        run(bash,"./package.sh",cwd=desktop,env=env,timeout=5400,
            log_path=out/(tree.name+"-build.txt"))
        app = tree/APP
        binaries.append(hashlib.sha256((app/"LoomDesktop.exe").read_bytes()).hexdigest())
        test_env = dict(env, LOOM_HOST_LIBRARY=str(root/"cargo/release"),
                        PATH=os.pathsep.join([str(app),str(root/"cargo/release"),env["PATH"]]))
        swift_tests(desktop, test_env, out/(tree.name+"-tests.txt"))
        shots[tree.name] = shoot(app,out,tree.name)
        (out/"pictures.json").write_text(json.dumps(shots,indent=2))
    if binaries[0] == binaries[1]:
        raise RuntimeError("The two executables are identical")
    (out/"binaries.json").write_text(json.dumps(dict(zip(("base", "head"), binaries)), indent=2))
    if shots["base"] != shots["head"]:
        raise RuntimeError("Pictures differ, see evidence")
    for tree in (before, after):
        git(tree,"diff","--exit-code","HEAD","--","tools/arena","Benchmarks","Devkit/desktop/Sources")
    run(sys.executable,"-B","tools/arena/arena","duel","--backend","desktop","--base",before,"--head",after,
        "--runs",str(RUNS),"--keep",out/"reports","--json",out/"verdict.json",*BENCHES,cwd=after,env=env,timeout=2700)
    counts = {}
    for name,sha in revisions.items():
        counts[name] = check_report(json.loads((out/"reports"/(name+".json")).read_text(encoding="utf-8")),sha)
    if counts["base"] != counts["head"]:
        raise RuntimeError("The reports have different sample counts")
    result = json.loads((out/"verdict.json").read_text(encoding="utf-8"))
    print(json.dumps({k:result.get(k) for k in ("passed","wins","worse","gates")}, indent=2),flush=True)
    check_verdict(result, revisions)

if __name__ == "__main__":
    main()
