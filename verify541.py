"""Compare a pinned Windows release with the same sources plus story-ring.patch."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from PIL import Image

HERE = Path(__file__).resolve().parent
BASE = "4a8888988ff66bd3ca4a4fcd712f42c84d1cb8e6"
BENCHES = ("chatlist-animated-rows", "stories-collapse")
CHANGED = {"Sources/LoomDesktop/"+x+".swift" for x in ("Painter","StoryRing","Vector")}
CHANGED.add("Tests/LoomDesktopTests/StoryRingPaintTests.swift")
APP = Path("Devkit/desktop/dist/LoomDesktop")
def run(*args, cwd, env=None, capture=False, timeout=3000):
    print("+", *args, flush=True)
    out = subprocess.run(args, cwd=cwd, env=env, stdout=subprocess.PIPE if capture else None,
                         stderr=subprocess.STDOUT if capture else None, timeout=timeout)
    log = (out.stdout or b"").decode("utf-8", errors="replace").strip()
    if out.returncode and capture:
        print(log, flush=True)
    out.check_returncode()
    return log

def git(root, *args):
    return run("git", *args, cwd=root, capture=True)

def shoot(app, out, label):
    values = {}
    for mode in ("Day", "Night"):
        path = out / f"{label}-{mode}.png"
        run(app/"LoomDesktop.exe", HERE/"rings.loom", "--theme", mode, "--shot", path,cwd=app,timeout=120)
        with Image.open(path) as image:
            rgba = image.convert("RGBA")
            if len(rgba.getcolors(1<<20) or [0]*100) < 32:
                raise RuntimeError("Empty or invalid screenshot")
            values[mode] = [*image.size,hashlib.sha256(rgba.tobytes()).hexdigest()]
    if values["Day"] == values["Night"]:
        raise RuntimeError("Theme switch had no effect")
    return values

def check_report(report, expected):
    if report["platform"] != "windows" or report["commit"] != expected:
        raise RuntimeError("Wrong platform or revision")
    for name in BENCHES:
        row = report["benches"][name]
        if row.get("failed") or not {"cycles","memory","time"}.issubset(row["tracks"]):
            raise RuntimeError(f"Incomplete results for {name}")
        for k in ("cycles","memory","time"):
            batches = row["tracks"][k]["batches"]
            if len(batches)<2 or any(len(b)<5 or min(b)<=0 for b in batches):
                raise RuntimeError(f"Incomplete {k} samples for {name}")

def main():
    repo = Path.cwd().resolve()
    out = repo/"evidence"
    out.mkdir(exist_ok=False)
    root = Path(os.environ["RUNNER_TEMP"]).resolve()/"loom541"
    root.mkdir(exist_ok=False)
    env = dict(os.environ, CARGO_TARGET_DIR=str(root/"cargo"), PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    env.pop("LOOM_DESKTOP", None)
    env.pop("LOOM_HOST_LIBRARY", None)
    env.pop("LOOM_PLATFORM_SERVICES", None)
    bash = shutil.which("bash", path=str(Path(os.environ["ProgramFiles"])/"Git"/"bin"))
    if not bash:
        raise RuntimeError("Git Bash not found")
    before, after = root/"base", root/"head"
    for tree in (before, after):
        git(repo, "worktree", "add","--detach",str(tree),BASE)
    patch = HERE/"story-ring.patch"
    git(after,"apply","--check",str(patch))
    git(after,"apply",str(patch))
    git(after,"diff","--check")
    if set(git(after,"diff","--name-only").splitlines()) != {"Devkit/desktop/"+x for x in CHANGED}:
        raise RuntimeError("Unexpected files changed")
    git(after,"add","--","Devkit/desktop")
    git(after,"-c","user.name=Local comparison","-c","user.email=comparison@localhost","commit","-m","Apply story ring experiment for measurement only")
    revisions = {t.name:git(t,"rev-parse","HEAD") for t in (before,after)}
    (out/"versions.json").write_text(json.dumps(revisions,indent=2))
    shots = {}
    binaries = []
    for tree in (before,after):
        desktop = tree/"Devkit/desktop"
        run(bash,"./package.sh",cwd=desktop,env=env,timeout=5400)
        app = tree/APP
        binaries.append(hashlib.sha256((app/"LoomDesktop.exe").read_bytes()).hexdigest())
        test_env = dict(env, LOOM_HOST_LIBRARY=str(root/"cargo/release"),
                        PATH=os.pathsep.join([str(app),str(root/"cargo/release"),env["PATH"]]))
        log = run("swift","test","-c","release","-Xswiftc","-enable-testing","--filter","StoryRingPaintTests",
                  cwd=desktop,env=test_env,capture=True)
        (out/(tree.name+"-tests.txt")).write_text(log, encoding="utf-8")
        print(log[-2500:],flush=True)
        cases = (desktop/"Tests/LoomDesktopTests/StoryRingPaintTests.swift").read_text(encoding="utf-8")
        import re
        expected = re.findall(r"func (test\w+)\(",cases)
        if not expected or not all(t in log for t in expected):
            raise RuntimeError("Swift test run omitted one or more cases")
        shots[tree.name] = shoot(app,out,tree.name)
        (out/"pictures.json").write_text(json.dumps(shots,indent=2))
    if binaries[0] == binaries[1]:
        raise RuntimeError("The two executables are identical")
    if shots["base"] != shots["head"]:
        raise RuntimeError("Pictures differ, see evidence")
    for tree in (before, after):
        git(tree,"diff","--exit-code","HEAD","--","tools/arena","Benchmarks","Devkit/desktop/Sources")
    run(sys.executable,"-B","tools/arena/arena","duel","--backend","desktop","--base",before,"--head",after,
        "--runs","5","--keep",out/"reports","--json",out/"verdict.json",*BENCHES,cwd=after,env=env,timeout=2700)
    for name,sha in revisions.items():
        check_report(json.loads((out/"reports"/(name+".json")).read_text(encoding="utf-8")),sha)
    result = json.loads((out/"verdict.json").read_text(encoding="utf-8"))
    print(json.dumps({k:result.get(k) for k in ("passed","wins","worse","gates")}, indent=2),flush=True)
    if not result["passed"]:
        raise RuntimeError("Arena reported a regression or failure")

if __name__ == "__main__":
    main()
