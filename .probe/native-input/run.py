"""Compare three independent editor, keyboard and row-motion changes on native macOS."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
BASE = "e08154612f30baf95aafe4a9b257198328b0c63b"
MANIFEST = "dba1c318cbddbe5282061d3cfe7cc2129104bcb0a05e4b9c3ae4d00badd2f9d6"
REPO = "Kapuletti27/Loom"
PREFIX = {"3428": "edit_", "3433": "focus_", "3435": "row_"}
NEW = {"LoomTests.FocusTraversalTests/testTabEntersTheUnbuiltEndsOfAButtonList",
       "LoomUIPortableTests.RowMotionLayersTests/testOnlyAbsentRowsFadeAtTheirCapturedFrameAfterTheOutermostChange"}
REQUIRES_27 = "LoomUITests.SearchTests/testVisualSearchSelectionAndComposedCharacters"
KEEP = {"LoomTests", "LoomUITests", "LoomUIPortableTests"}
CASE = re.compile(r"""^Test Case ['"](?:-\[([\w.]+) (\w+)\]|([\w.]+)[./](\w+))['"] (started|passed|failed|skipped)\b""")
TOTAL = re.compile(r"^Executed (\d+) tests?, (?:with (\d+) tests? skipped and |with (\d+) skipped and |with )(\d+) failures? \((\d+) unexpected\)")
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def blob(raw):
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()

def key(names):
    return digest(("\n".join(sorted(names)) + "\n").encode())

def emit(kind, **data):
    print("NATIVE " + json.dumps(dict(kind=kind, **data), sort_keys=True), flush=True)

class Invalid(Exception):
    pass

def require(ok, name):
    if not ok:
        raise Invalid(name)

def read(p):
    require(p.is_file() and not p.is_symlink() and p.absolute() == p.resolve(), "file")
    return p.read_bytes()

def output(*args):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    require(p.returncode == 0, "command-" + args[0])
    return p.stdout.decode().strip()

def git(*args):
    return output("git", *args)

def load():
    b = read(HERE / "manifest.json")
    require(digest(b) == MANIFEST, "manifest")
    m = json.loads(b)
    require(m["base"] == BASE and set(m["product"]) == set(PREFIX), "pin")
    for name, expected in m["inputs"].items():
        require(digest(read(HERE / name)) == expected, "payload")
    require({p.name for p in HERE.iterdir()} == set(m["inputs"]) | {"manifest.json", "run.py"}, "extra-files")
    all_names = [n for g in m["groups"].values() for n in g]
    require(len(all_names) == len(set(all_names)) == 178 and NEW <= set(all_names), "selectors")
    require(all(re.fullmatch(r"Loom\w+Tests\.\w+/test\w+|LoomTests\.\w+/test\w+", n) for n in all_names), "identifier")
    return m

def diff(name, reverse=False):
    options = ["-R"] if reverse else []
    path = str(HERE / name)
    git("apply", "--check", "--whitespace=error-all", *options, path)
    git("apply", "--whitespace=error-all", *options, path)

VIRTUAL = "VirtualButtonResponderTests.swift"
TEST_DIR = Path("Tests/LoomUITests")

def fixture(name, label):
    b = read(HERE / name)
    if name == VIRTUAL and label != "3433":
        new = b"f.view.placeFocusRing(install: true)"
        require(b.count(new) == 1, "ring-call")
        b = b.replace(new, b"f.view.placeFocusRing()")
    return b

def ring_signature(old, new):
    path = TEST_DIR / VIRTUAL
    require(read(path) == fixture(VIRTUAL, old), "ring-source")
    path.write_bytes(fixture(VIRTUAL, new))

def check_files(m, label):
    require(git("rev-parse", "HEAD") == BASE and git("rev-parse", "HEAD^{tree}") == m["tree"], "revision")
    expected = dict(m["sourceTests"])
    tracked = set()
    for name, pair in m["overlays"].items():
        expected[name] = pair[1]
        tracked.add(name)
    for issue, files in m["product"].items():
        for name, pair in files.items():
            expected[name] = pair[issue == label]
            if issue == label:
                tracked.add(name)
    extras = {"Tests/LoomUITests/" + n: h for n, h in m["extras"].items()}
    require(not git("diff", "--cached", "--name-only"), "index")
    require(set(git("diff", "HEAD", "--name-only").splitlines()) == tracked, "tracked")
    require(set(git("ls-files", "--others", "--exclude-standard").splitlines()) == set(extras), "untracked")
    extras["Tests/LoomUITests/" + VIRTUAL] = blob(fixture(VIRTUAL, label))
    expected.update(extras)
    require(all(blob(read(Path(n))) == h for n, h in expected.items()), "blobs")
    return key([n + " " + h for n, h in expected.items()])

def restrict_tests(m):
    require(not git("status", "--porcelain", "--untracked-files=all"), "checkout")
    for label, files in {**m["product"], "fixtures": m["overlays"]}.items():
        for name, pair in files.items():
            require(git("rev-parse", "HEAD:" + name) == pair[0] == blob(read(Path(name))), "base-blob")
    for issue in PREFIX:
        git("apply", "--check", "--whitespace=error-all", str(HERE / (issue + ".diff")))
    before = json.loads(output("swift", "package", "dump-package"))
    require(not before.get("dependencies"), "dependencies")
    diff("package.diff")
    original = [t["name"] for t in before["targets"] if t["type"] == "test"]
    require(sorted(original) == m["packageTests"] and KEEP <= set(original), "original-tests")
    kept = []
    for t in before["targets"]:
        if t["type"] == "test" and t["name"] not in KEEP:
            continue
        if t["name"] == "LoomUIPortableTests":
            t = dict(t, sources=m["portable"])
        kept.append(t)
    after = json.loads(output("swift", "package", "dump-package"))
    require(after == dict(before, targets=kept), "package-graph")
    for name in m["fixturePairs"].values():
        diff(name)
    for name in m["fixtures"]:
        dest = TEST_DIR / name
        with dest.open("xb") as f:
            f.write(fixture(name, "A"))
    return check_files(m, "A")

def groups(m, label):
    result = {}
    for group, tests in m["groups"].items():
        if label == "A":
            result[group] = [n for n in tests if n not in NEW]
        elif group.startswith(PREFIX[label]):
            result[group] = tests
    expected = {"A": 176, "3428": 77, "3433": 40, "3435": 61}
    require(sum(map(len, result.values())) == expected[label] and all(result.values()), "plan")
    return result

def flags(triple):
    return ["--disable-swift-testing", "--jobs", "2", "-Xswiftc", "-target", "-Xswiftc", triple,
            "-Xswiftc", "-Xfrontend", "-Xswiftc", "-disable-round-trip-debug-types"]

def logs(out, name, args):
    dest = out / (name + ".txt")
    start = time.monotonic()
    with dest.open("xb") as log:
        rc = subprocess.call(args, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    raw = read(dest)
    meta = dict(status=rc, sha256=digest(raw), seconds=round(time.monotonic() - start, 3))
    return ANSI.sub("", raw.decode("utf-8", errors="replace")), meta

def errors(text):
    result = []
    for line in text.splitlines():
        if "error:" not in line:
            continue
        match = re.search(r"(\w+\.swift):(\d+)(?::\d+)?: (?:fatal )?error:", line)
        reason = next((name for name, part in [("compile", "cannot find"), ("type", "cannot convert"),
            ("access", "inaccessible"), ("availability", "only available"), ("member", "has no member"),
            ("deployment", "minimum deployment"), ("link", "link command"), ("assertion", "XCTAssert"),
            ("unwrap", "XCTUnwrap"), ("build", "build failed")] if part in line), "other")
        value = [match[1], int(match[2]), reason] if match else ["-", 0, reason]
        if value not in result:
            result.append(value)
        if len(result) == 10:
            break
    return result

def discover(text, tests, triple):
    counts, compiled = Counter(), Counter()
    for line in text.splitlines():
        if "swift-frontend" in line and " -module-name " in line:
            mod = re.search(r"\s-module-name\s+(\w+)", line)
            targets = re.findall(r"\s-target\s+(\S+)", line)
            if mod and targets and targets[-1] in (triple, triple + ".0"):
                compiled[mod[1]] += 1
        elif len(line) <= 360:
            counts[line.strip()] += 1
    return compiled, sorted(n for n in tests if counts[n] != 1)

def build(label, tests, triple, out):
    text, info = logs(out, label + "-build", ["swift", "test", "list", "-v", *flags(triple)])
    compiled, missing = discover(text, tests, triple)
    need = {"A": ["LoomUI", "LoomCore", "LoomCoreAnimationCA", *sorted(KEEP)], "3428": ["LoomUI"],
            "3433": ["LoomCore", "LoomUI", "LoomTests"], "3435": ["LoomCore", "LoomCoreAnimationCA", "LoomUI", "LoomUIPortableTests"]}[label]
    records = {name: compiled[name] for name in need}
    emit("build", phase=label, **info, expected=len(tests), names=key(tests), missing=missing[:8],
         incomplete=len(missing), modules=records, errors=errors(text) if info["status"] else [])
    require(info["status"] == 0 and not missing and all(records.values()), "build-or-discovery")

def parse(text, ids, code):
    aliases = {alias: n for n in ids for alias in (n, n.split(".", 1)[1])}
    starts, ends, totals = set(), {}, []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("Test Case "):
            match = CASE.match(line)
            require(match, "case-format")
            a, b, c, d, tag = match.groups()
            n = aliases.get(f"{a or c}/{b or d}")
            require(n is not None, "unexpected-test")
            if tag == "started":
                require(n not in starts, "duplicate-start")
                starts.add(n)
            else:
                require(n in starts and n not in ends, "end")
                ends[n] = tag
        elif line.startswith("Executed "):
            summary = TOTAL.match(line)
            require(summary, "summary-format")
            count, long, short, failures, unexpected = map(int, summary.groups("0"))
            totals.append((count, long + short, failures, unexpected))
    require(set(ids) == starts == set(ends) and totals, "coverage")
    passed, failed, skipped = [[n for n in ids if ends[n] == status] for status in ("passed", "failed", "skipped")]
    count, skip, fails, unexpected = totals[-1]
    require(count == len(ids) and skip == len(skipped) and unexpected == 0, "summary")
    require(set(skipped) <= {REQUIRES_27}, "unexpected-skip")
    require((code == 0 and not failed and not fails) or (code == 1 and failed and fails >= len(failed)), "exit")
    return dict(passed=len(passed), failed=failed, skipped=skipped, count=count, failures=fails)

def run_group(label, name, ids, triple, out):
    pattern = "^(" + "|".join(map(re.escape, ids)) + ")$"
    cmd = ["swift", "test", "--skip-build", *flags(triple), "--filter", pattern]
    text, meta = logs(out, label + "-" + name, cmd)
    record = dict(phase=label, group=name, names=key(ids), errors=errors(text), **meta)
    try:
        summary = parse(text, ids, meta["status"])
    except Invalid as exc:
        emit("incomplete", **record, problem=str(exc))
        return False
    emit("cases", **record, **summary)
    return not summary["failed"] or (label == "A" and name in {
        "edit_boundaries", "focus_virtual", "focus_reflow", "focus_veto", "focus_window", "row_clip"})

def phases(m, out, target):
    baseline = restrict_tests(m)
    emit("prepared", baseline=baseline, base=BASE, manifest=MANIFEST, deployment=target)
    results = {}
    for label in ("A", "3428", "3433", "3435"):
        if label != "A":
            require(check_files(m, "A") == baseline, "before")
            diff(label + ".diff")
            if label == "3433":
                ring_signature("A", label)
        before = check_files(m, label)
        emit("start", phase=label, tree=before, installArgument=label == "3433")
        ready = False
        try:
            plan = groups(m, label)
            build(label, [n for tests in plan.values() for n in tests], target, out)
            ready = True
            states = [run_group(label, name, tests, target, out) for name, tests in plan.items()]
            results[label] = all(states)
        except Invalid as exc:
            emit("incomplete", phase=label, problem=str(exc))
            results[label] = False
        finally:
            require(check_files(m, label) == before, "post")
            if label != "A":
                if label == "3433":
                    ring_signature(label, "A")
                diff(label + ".diff", True)
            require(check_files(m, "A") == baseline, "restore")
            emit("restore", phase=label, baseline=baseline)
        if label == "A" and not ready:
            break
    require(load() == m, "end-inputs")
    emit("end", checks=results)
    return 0 if len(results) == 4 and all(results.values()) else 1

def main():
    require(__debug__ and sys.flags.isolated and sys.dont_write_bytecode, "python")
    require(sys.platform == "darwin" and platform.machine() == "arm64", "platform")
    require(output("sw_vers", "-productVersion").startswith("26."), "os")
    require(os.environ.get("GITHUB_REPOSITORY") == REPO and os.environ.get("GITHUB_RUN_ATTEMPT") == "1", "repo")
    require(os.environ.get("DEVELOPER_DIR") == "/Applications/Xcode_26.2.app/Contents/Developer", "xcode-path")
    require(not any(k in os.environ for k in ("LOOM_PORTABLE", "LOOM_ANDROID", "SWIFTPM_TESTS_SKIP")), "environment")
    m = load()
    require(os.environ["GITHUB_REF"] == "refs/heads/" + m["branch"], "branch")
    require(HERE == Path(os.environ["GITHUB_WORKSPACE"]).resolve() / ".probe/native-input", "driver")
    work = Path(os.environ["RUNNER_TEMP"]).resolve() / "one-loom-check"
    require(Path.cwd() == work / "product", "product")
    out = work / "logs"
    out.mkdir()
    require(output("xcodebuild", "-version").splitlines()[0] == "Xcode 26.2", "xcode")
    require(re.search(r"Swift version 6\.2(?:[. ]|$)", output("swift", "--version")), "swift")
    platform_path = output("xcrun", "--sdk", "macosx", "--show-sdk-platform-path")
    lib = Path(platform_path) / "Developer/Library/Frameworks/XCTest.framework/XCTest"
    raw = output("xcrun", "vtool", "-show-build", str(lib))
    versions = re.findall(r"^\s*platform\s+MACOS\s*\n\s*minos\s+(\d{1,2}\.\d{1,2}(?:\.\d{1,2})?)\s*$", raw, re.M)
    require(versions, "xctest")
    target = "arm64-apple-macosx" + max(["12.0", *versions], key=lambda v: tuple(map(int, v.split("."))))
    output("swift", "-e", """import AppKit
let app = NSApplication.shared
guard !NSScreen.screens.isEmpty else { exit(2) }
let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 40, height: 40), styleMask: .borderless, backing: .buffered, defer: false)
window.orderFront(nil)
guard window.windowNumber > 0 else { exit(3) }""")
    return phases(m, out, target)

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Invalid as exc:
        emit("invalid", problem=str(exc))
        sys.exit(1)
