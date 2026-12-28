"""One native candidate run followed by isolated controls on the pinned base."""
from collections import Counter
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
HEAD = "5c222adda12d070c1db48aa6eb65b62ca1d5fc55"
TREE = "5b70d4df5cf9420be6d81c7b7cf961504d887e73"
CLIP = "Tests/LoomUITests/RowMotionTests.swift"
COST = Path("Tests/LoomUITests/RowCaptureCostsTests.swift")
KEEP = {"LoomUITests", "LoomUIPortableTests"}
STOCK = ["plans", "rows", "layers", "window"]
CASE = re.compile(r"""^Test Case ['"](?:-\[([\w.]+) (\w+)\]|([\w.]+)[./](\w+))['"] (started|passed|failed|skipped)\b""")
SUMMARY = re.compile(r"^Executed (\d+) tests?, with (\d+) failures? \((\d+) unexpected\)")
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
stage = "inputs"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def blob(data):
    return sha1(b"blob %d\0" % len(data) + data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL).decode().strip()


def read(name):
    path = HERE / name
    require(path.is_file() and not path.is_symlink(), "missing-driver-input")
    data = path.read_bytes()
    require(digest(data) == spec["inputs"][name], "driver-hash")
    return data


def receipt(name, **record):
    with (out / (name + ".json")).open("x", encoding="utf8") as f:
        json.dump(record, f, indent=2, sort_keys=True)
    print("ROWS", name, digest((out / (name + ".json")).read_bytes()), flush=True)


def verify(candidate, clip, cost):
    require(git("rev-parse", "HEAD") == HEAD and git("rev-parse", "HEAD^{tree}") == TREE, "head")
    require(not git("diff", "--cached", "--name-only"), "index")
    changed = set(spec["product"]) if candidate else set()
    changed.add("Package.swift")
    if clip:
        changed.add(CLIP)
    require(set(git("diff", "--name-only", "HEAD").splitlines()) == changed, "scope")
    extras = git("ls-files", "--others", "--exclude-standard").splitlines()
    require(extras == ([COST.as_posix()] if cost else []), "extras")
    if cost:
        require(not COST.is_symlink() and COST.read_bytes() == read(COST.name), "cost-fixture")
    expected = {name: pair[int(candidate)] for name, pair in spec["product"].items()}
    expected.update(spec["unchanged"])
    expected[CLIP] = spec["clip"][int(clip)]
    expected["Package.swift"] = spec["package"][1]
    for path, oid in expected.items():
        require(not Path(path).is_symlink() and blob(Path(path).read_bytes()) == oid, "blob")


def apply(name, reverse=False):
    data = read(name)
    for flags in (["--check"], []):
        subprocess.run(["git", "apply", "--whitespace=error-all", *(["--reverse"] if reverse else []), *flags, "-"],
                       input=data, stderr=subprocess.DEVNULL, check=True)


def dump():
    return json.loads(subprocess.check_output(["swift", "package", "dump-package"], stderr=subprocess.DEVNULL))


def prepare():
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    require(sys.platform == "darwin" and Path.cwd() == root / "Loom" and out == root / "receipts", "checkout")
    require(HERE == root / "driver/.probe/row-clip" and git("-C", str(HERE), "rev-parse", "HEAD") == os.environ["GITHUB_SHA"], "driver")
    require(os.environ["GITHUB_REF"] == "refs/heads/" + spec["branch"] and os.environ["GITHUB_RUN_ATTEMPT"] == "1", "dispatch")
    require(git("rev-parse", "HEAD") == spec["head"] == HEAD and git("rev-parse", "HEAD^{tree}") == spec["tree"] == TREE, "source")
    require(not git("rev-parse", "--show-prefix") and not git("status", "--porcelain", "--untracked-files=all", "--ignored"), "dirty")
    for name in spec["inputs"]:
        read(name)
    require({p.name for p in HERE.iterdir()} == set(spec["inputs"]) | {"manifest.json"}, "driver-files")
    for path, pair in {**spec["product"], CLIP: spec["clip"], "Package.swift": spec["package"]}.items():
        require(git("rev-parse", "HEAD:" + path) == pair[0] == blob(Path(path).read_bytes()), "before-blob")
    before = dump()
    apply("package.diff")
    retained = []
    removed = []
    for t in before["targets"]:
        if t["type"] == "test" and t["name"] not in KEEP:
            removed.append(t["name"])
            continue
        if t["name"] == "LoomUIPortableTests":
            t = dict(t, sources=spec["shared_sources"])
        retained.append(t)
    require(sorted(removed) == spec["removed"] and len(removed) == 19, "package-tests")
    require(dump() == dict(before, targets=retained), "package-graph")
    verify(False, False, False)
    apply("product.diff")
    verify(True, False, False)
    print("ROWS upstream", HEAD, "patch", spec["inputs"]["product.diff"], "clip", spec["inputs"]["mac-clip.diff"], flush=True)
    receipt("prepared", head=HEAD, inputs=spec["inputs"], stock=spec["groups"], omitted=removed)


def command(label, *args):
    global stage
    stage = label
    print("ROWS begin", label, flush=True)
    with tempfile.TemporaryFile() as stream:
        rc = subprocess.run(["swift", "test", *args], stdout=stream, stderr=subprocess.STDOUT).returncode
        stream.seek(0)
        data = stream.read()
    text = ANSI.sub("", data.decode(errors="replace"))
    if rc:
        found = []
        for match in re.finditer(r"(?:^|/)([A-Za-z0-9_+-]+\.swift):(\d{1,5})(?::\d+)?: (?:fatal )?error: (.+)", text, re.M):
            kind = next((k for k, rx in (("assert", "XCTAssert|XCTUnwrap|failed -"), ("access", "inaccessible"),
                ("type", "cannot (convert|assign)|ambiguous"), ("api", "no member|cannot find"),
                ("isolation", "actor|isolated|Sendable"), ("target", "unavailable|only available")) if re.search(rx, match[3])), "other")
            source = match[1] + ":" + match[2] + " " + kind
            if source not in found:
                found.append(source)
                print("ROWS source", source)
            if len(found) == 12:
                break
        for tag, pattern in (("link", "undefined symbols|linker command failed"), ("disk", "no space left"),
                             ("crash", "signal [0-9]+|abort trap"), ("option", "unknown option|unexpected argument")):
            if re.search(pattern, text, re.I):
                print("ROWS failure", tag)
    print("ROWS log", label, "exit", rc, "sha256", digest(data), flush=True)
    return text, {"exit_code": rc, "log_sha256": digest(data)}


def discover(label, groups, recompiled):
    text, record = command(label, "list", "-v", *flags)
    lines = Counter(line.strip() for line in text.splitlines())
    ids = [n for group in groups for n in spec["groups"][group]]
    missing = [name for name in ids if lines[name] != 1]
    for name in missing[:5]:
        print("ROWS missing", name)
    compiled = Counter()
    for line in text.splitlines():
        if "swift-frontend" not in line:
            continue
        mod = re.search(r"\s-module-name\s+(\w+)", line)
        targets = re.findall(r"\s-target\s+(\S+)", line)
        if mod and targets and targets[-1] in (target, target + ".0"):
            compiled[mod[1]] += 1
    print("ROWS frontend", label, {name:compiled[name] for name in recompiled}, flush=True)
    receipt(label, **record, groups=groups, ids=ids, missing=missing, frontend=dict(compiled))
    require(not record["exit_code"], "build")
    require(not missing and len(ids) == len(set(ids)), "discovery")
    require(all(compiled[name] for name in recompiled), "target")


def parse(text, ids):
    aliases = {key: full for full in ids for key in (full, full.split(".", 1)[1])}
    observed = {n: [] for n in ids}
    totals = []
    for row in text.splitlines():
        row = row.strip()
        if row.startswith("Test Case "):
            m = CASE.match(row)
            require(m, "case-format")
            name = aliases.get((m[1] or m[3]) + "/" + (m[2] or m[4]))
            require(name in observed, "unexpected-case")
            observed[name].append(m[5])
        elif row.startswith("Executed "):
            m = SUMMARY.match(row)
            require(m and int(m[2]) == int(m[3]) == 0, "summary-errors")
            totals.append(int(m[1]))
        elif re.search(r"\b(skipped|XCTSkip|expected failure|no matching test cases)\b", row, re.I):
            raise ValueError("skip")
    require(all(v == ["started", "passed"] for v in observed.values()), "events")
    require(totals and totals[-1] == len(ids), "total")
    return observed


def samples(text):
    rows = {}
    for key, full, reset, pics, cleared, timings in re.findall(
            r"^ROWCOST (hosted|primary|parts) (\d+) (\d+) (\d+) (\d+) (\d+(?:,\d+){8})\s*$", text, re.M):
        series = [int(t) for t in timings.split(",")]
        require(key not in rows and min(series) > 0 and int(full) >= 32, "cost-series")
        require(key != "primary" or int(pics) >= 2, "image-storage")
        rows[key] = dict(captured=[int(full), int(reset)], images=[int(pics), int(cleared)], ns=series, median_ns=median(series))
        print("ROWS", stage, key, json.dumps(rows[key], sort_keys=True))
    require(set(rows) == {"hosted", "primary", "parts"}, "cost-count")
    return rows


def run(label, group):
    ids = spec["groups"][group]
    pattern = "^(" + "|".join(re.escape(s) for s in ids) + ")$"
    text, record = command(label, "--skip-build", *flags, "--filter", pattern)
    try:
        record["observed"] = parse(text, ids)
        require(not record["exit_code"], "test-exit")
        if group == "cost":
            record["cost"] = samples(text)
        record["status"] = "passed"
    except ValueError as error:
        record["status"] = str(error)
        for name in ids:
            if not any(name.split("/")[-1] in line and " passed " in line for line in text.splitlines()):
                print("ROWS incomplete", name)
    receipt(label, **record, ids=ids)
    print("ROWS result", label, record["status"], len(ids), flush=True)
    return record["status"] == "passed"


def main():
    global stage
    prepare()
    native = ["LoomCore", "LoomCoreAnimationCA", "LoomUI", "LoomUITests", "LoomUIPortableTests"]
    discover("stock-list", STOCK, native)
    results = {name:run("stock-" + name, name) for name in STOCK}
    verify(True, False, False)
    print("ROWS stock", sum(len(spec["groups"][g]) for g in STOCK), results, flush=True)
    stage = "clip-install"
    apply("mac-clip.diff")
    verify(True, True, False)
    discover("candidate-clip-list", ["clip"], ["LoomUITests"])
    results["candidate-clip"] = run("candidate-clip", "clip")
    stage = "cost-install"
    verify(True, True, False)
    with COST.open("xb") as f:
        f.write(read(COST.name))
    verify(True, True, True)
    discover("candidate-cost-list", ["cost"], ["LoomUITests"])
    results["candidate-cost"] = run("candidate-cost", "cost")
    stage = "reference"
    verify(True, True, True)
    apply("product.diff", reverse=True)
    verify(False, True, True)
    discover("reference-list", ["clip", "cost"], ["LoomCore", "LoomCoreAnimationCA"])
    for group in ["clip", "cost"]:
        results["reference-" + group] = run("reference-" + group, group)
    verify(False, True, True)
    stage = "matrix"
    receipt("matrix", results=results, product=spec["inputs"]["product.diff"], base=HEAD)
    print("ROWS final", results, flush=True)
    require(all(results.values()), "matrix")


if __name__ == "__main__":
    try:
        out = Path(sys.argv[1]).resolve()
        target = sys.argv[2]
        require(re.fullmatch(r"arm64-apple-macosx\d+\.\d+(?:\.\d+)?", target), "deployment")
        flags = ["--disable-swift-testing", "-Xswiftc", "-target", "-Xswiftc", target,
                 "-Xswiftc", "-Xfrontend", "-Xswiftc", "-disable-round-trip-debug-types"]
        spec = json.loads((HERE / "manifest.json").read_bytes())
        main()
    except (KeyError, ValueError, OSError, subprocess.CalledProcessError) as err:
        code = str(err) if type(err) is ValueError and re.fullmatch("[a-z-]+", str(err)) else "inputs-or-io"
        print("ROWS error", stage, code, flush=True)
        raise SystemExit(1)
