"""Pinned LoomDesktop checks for the generic path implementation used in #541."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

from verify541 import APP, BENCHES, RUNS, check_report, check_verdict, emit, git, local_patch, run, shoot

HERE = Path(__file__).resolve().parent
BASE = "14a8058f32553d16a95929cb90b4d496f57cd159"
PATCH = HERE / "desktop-paths.patch"
SCENES = Path("Benchmarks/LoomLayoutBench/Scenes/Scenarios")
BLOBS = {
    "Devkit/desktop/Sources/LoomDesktop/Images.swift":
        ("ffc4d105b673cd6dd7f00ac7448df6e28797e79c", "c5d30ae428d0f2f4f7c21e53e5a5fdf41a6a4e2d"),
    "Devkit/desktop/Sources/LoomDesktop/Masks.swift":
        ("ac1c53af205806b3f12fd452f0ed5def8175bf62", "56c6d9fb493c721902f72d158c3391330a9657a9"),
    "Devkit/desktop/Sources/LoomDesktop/Painter.swift":
        ("1331d7cdc0110ed717807f2570c26bfee06a8148", "c31b82eef653cd0285b36852444d674d0f5db79b"),
    "Devkit/desktop/Sources/LoomDesktop/Stroke.swift":
        ("4621b7987e29bdb3b9cce1f93583053ed0e64e8b", "0ba26bcd7079b1235ffdf337d93179e47d9913c2"),
    "Devkit/desktop/Tests/LoomDesktopTests/PaintTests.swift":
        ("e6150d2525246e4a8b8cd666e08ec5ca2766be9b", "8466cf43b4e012f619ddaad7e363d41ac8996371"),
    "Devkit/desktop/Tests/LoomDesktopTests/StrokeOutlineTests.swift":
        ("adc3b44817fe0cc5084bb28b17e47f8a6d6e6f41", "22a35e842ae2a462f601f3b120b2006586cc3d73"),
}
FIXED = {
    "tools/arena/arena": "ade4f50abc2d09fa1444bd986874254d198a4e97",
    "tools/arena/records.json": "53ad89afcd3f17a9ab7d5605b6b06978ba72a513",
    str(SCENES / "kit.loom"): "a6db1d9148ccb45bfad34aadac1485e19a5e14b0",
    str(SCENES / "chatlist-animated-rows.loom"): "f7e8450fd1b59fe7dcf7bb1dc297747b0882026b",
    str(SCENES / "stories-collapse.loom"): "58f700e7669632db422fadfc2954808f3903884c",
}
SUITES = ("PaintTests", "StrokeOutlineTests", "VectorBoundsTests", "VectorPictureTests")


def check_sources(tree, version):
    for path, expected in {**FIXED, **{k: v[version] for k, v in BLOBS.items()}}.items():
        data = (tree / path).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != expected:
            raise RuntimeError(f"Unexpected contents of {path}")


def change(tree, patch):
    git(tree, "apply", "--check", str(patch))
    git(tree, "apply", str(patch))
    git(tree, "diff", "--check")
    if set(git(tree, "diff", "--name-only").splitlines()) != set(BLOBS):
        raise RuntimeError("Unexpected change set")
    if git(tree, "ls-files", "--others", "--exclude-standard"):
        raise RuntimeError("Unexpected untracked files")
    check_sources(tree, 1)


def preflight(source):
    with tempfile.TemporaryDirectory(prefix="verify541-") as tmp:
        tree = Path(tmp) / "copy"
        for name in (*BLOBS, *FIXED):
            (tree/name).parent.mkdir(parents=True, exist_ok=True)
            (tree/name).write_bytes((source/name).read_bytes().replace(b"\r\n", b"\n"))
        check_sources(tree, 0)
        git(tree, "init", "-q")
        git(tree, "config", "core.autocrlf", "false")
        git(tree, "add", "-f", "--", "Devkit", "tools", "Benchmarks")
        patch = local_patch(PATCH, Path(tmp))
        change(tree, patch)
        git(tree, "apply", "--reverse", str(patch))
        check_sources(tree, 0)
        git(tree, "diff", "--exit-code")
        change(tree, patch)
        emit("Verified source IDs, six-file patch, reverse application and unchanged Arena inputs.")


def prepare(repo, root, out):
    if git(repo, "rev-parse", "HEAD") != BASE:
        raise RuntimeError("Wrong checkout")
    root.mkdir(parents=True, exist_ok=False)
    patch = local_patch(PATCH, root)
    revisions = {}
    for label in ("base", "head"):
        tree = root / label
        git(repo, "-c", "core.autocrlf=false", "worktree", "add", "--detach", str(tree), BASE)
        check_sources(tree, 0)
        if label == "head":
            change(tree, patch)
            git(tree, "add", "--", *BLOBS)
            git(tree, "-c", "user.name=Local comparison", "-c", "user.email=comparison@localhost",
                "commit", "-m", "Compare cached outlines and stroke ends locally")
        revisions[label] = git(tree, "rev-parse", "HEAD")
    (out/"versions.json").write_text(json.dumps(revisions, indent=2))
    (out/"inputs.json").write_text(json.dumps(dict(files=BLOBS, fixed=FIXED,
        patch=hashlib.sha256(patch.read_bytes()).hexdigest()), indent=2))
    emit("Revisions", revisions)


def case_names(desktop):
    names = set()
    for suite in SUITES:
        swift = desktop / "Tests/LoomDesktopTests" / (suite + ".swift")
        found = re.findall(r"func (test\w+)\(", swift.read_text(encoding="utf-8"))
        if not found:
            raise RuntimeError(f"No cases found in {suite}")
        names.update((suite, name) for name in found)
    return names


def verify_cases(expected, log):
    passed = set(re.findall(r"Test Case [^\n]*?\b(\w+Tests)[. /]+(test\w+)\b[^\n]*?\bpassed\b", log))
    if not expected or expected - passed:
        raise RuntimeError(f"Missing passing tests: {sorted(expected - passed)}")
    emit("Confirmed individual XCTest results:", len(expected))


def desktop_tests(tree, out, env, label, full):
    desktop = tree / "Devkit/desktop"
    library = Path(env["CARGO_TARGET_DIR"]) / "release"
    env = dict(env, LOOM_HOST_LIBRARY=str(library), PATH=os.pathsep.join([str(library), env["PATH"]]))
    cmd = ["swift", "test", "-c", "release", "-Xswiftc", "-enable-testing",
           "-debug-info-format", "none", "-Xswiftc", "-use-ld=lld"]
    if full:
        cmd.append("--skip-build")
    else:
        cmd.extend(["--filter", "|".join(SUITES)])
    suffix = "all" if full else "focused"
    log = run(*cmd, cwd=desktop, env=env, timeout=6300, log_path=out/f"{label}-{suffix}.txt")
    if not full:
        verify_cases(case_names(desktop), log)
    elif not re.search(r"Executed [1-9]\d* tests?, with 0 failures?", log):
        raise RuntimeError("Full desktop suite has no passing XCTest summary")


def package(tree, out, env, label):
    bash = Path(os.environ["ProgramFiles"]) / "Git/bin/bash.exe"
    if not bash.is_file():
        raise FileNotFoundError(f"Git Bash is missing at {bash}")
    run(str(bash), "./package.sh", cwd=tree/"Devkit/desktop", env=env, timeout=6000,
        log_path=out/f"{label}-build.txt")
    app = tree/APP
    hashes = {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
              for f in (app/"LoomDesktop.exe", app/"loom_gpui.dll")}
    (out/f"{label}-binaries.json").write_text(json.dumps(hashes, indent=2))
    emit(label, hashes)


def pictures(root, out):
    scene = out / "path-rings.loom"
    shutil.copyfile(HERE / scene.name, scene)
    shutil.copyfile(root / "base" / SCENES / "kit.loom", out / "kit.loom")
    images = {}
    for label in ("base", "head"):
        images[label] = shoot(root/label/APP, out, label, scene)
        (out/"pictures.json").write_text(json.dumps(images, indent=2))
    if images["base"] != images["head"]:
        raise RuntimeError("Day/Night pixels differ")
    emit("Day/Night RGBA match", images["base"])


def duel(root, out, env, revisions):
    before, after = root/"base", root/"head"
    binaries = [json.loads((out/f"{key}-binaries.json").read_text()) for key in ("base", "head")]
    exe = "LoomDesktop.exe"
    if binaries[0][exe] == binaries[1][exe]:
        raise RuntimeError("Identical executables")
    for label, hashes in zip(("base", "head"), binaries):
        for name, expected in hashes.items():
            if hashlib.sha256((root/label/APP/name).read_bytes()).hexdigest() != expected:
                raise RuntimeError("Changed binary after build")
    run(sys.executable, "-B", "tools/arena/arena", "duel", "--backend", "desktop",
        "--base", before, "--head", after, "--runs", str(RUNS), "--keep", out/"reports",
        "--json", out/"verdict.json", *BENCHES, cwd=after, env=env, timeout=6300,
        log_path=out/"arena.txt")
    counts = {}
    for name, sha in revisions.items():
        report = json.loads((out/"reports"/(name+".json")).read_text(encoding="utf-8"))
        for bench, row in report["benches"].items():
            if row.get("failed"):
                emit(name, bench, row["failed"])
        counts[name] = check_report(report, sha)
    if counts["base"] != counts["head"]:
        raise RuntimeError("Different sample counts")
    verdict = json.loads((out/"verdict.json").read_text(encoding="utf-8"))
    for row in verdict["rows"]:
        emit(row["bench"], row["track"], row["before"], row["after"], row["gain"], row["result"])
    emit("Gates", verdict["gates"], "regressions", verdict["worse"])
    won = check_verdict(verdict, revisions)
    (out/"target.json").write_text(json.dumps({"provisional_cycles_win": won}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=("preflight", "prepare", "build", "tests", "full", "pictures", "duel"))
    parser.add_argument("label", nargs="?", choices=("base", "head"))
    args = parser.parse_args()
    repo = Path.cwd().resolve()
    if args.step == "preflight":
        return preflight(repo)
    root = Path(os.environ["RUNNER_TEMP"]) / "run541"
    out = HERE/"evidence"
    out.mkdir(exist_ok=True)
    env = dict(os.environ, CARGO_TARGET_DIR=str(root/"cargo"), PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    for key in ("LOOM_DESKTOP", "LOOM_HOST_LIBRARY", "LOOM_PLATFORM_SERVICES", "ARENA_HOME", "LOOM_SWIFT_FLAGS"):
        env.pop(key, None)
    if args.step == "prepare":
        return prepare(repo, root, out)
    revisions = json.loads((out/"versions.json").read_text())
    for i, label in enumerate(("base", "head")):
        tree = root / label
        if git(tree, "rev-parse", "HEAD") != revisions[label]:
            raise RuntimeError("Unexpected worktree")
        git(tree, "diff", "--exit-code", "HEAD", "--", "tools/arena", "Benchmarks", "Devkit/desktop/Sources", "Devkit/desktop/Tests")
        check_sources(tree, i)
    if args.step == "pictures":
        return pictures(root, out)
    if args.step == "duel":
        return duel(root, out, env, revisions)
    if args.label is None:
        parser.error("Select base or head")
    tree = root / args.label
    if args.step == "build":
        return package(tree, out, env, args.label)
    desktop_tests(tree, out, env, args.label, args.step == "full")


if __name__ == "__main__":
    main()
