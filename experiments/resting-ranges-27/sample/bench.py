"""Paired measurements of the desktop test harness. CPU is the calling Linux thread."""
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess as sp
import sys

lab = Path(__file__).resolve().parent
temp = Path(os.environ["RUNNER_TEMP"])
base, source = (os.environ[x] for x in ("BASE", "SOURCE"))
test = Path("src/desktop/window/step_tests.rs")


def checked(*args):
    return sp.run(args, check=True, text=True, stdout=sp.PIPE).stdout


def build(label, ref):
    paths = ["src/desktop/stage/" + name + ".rs" for name in ("cycle", "damage")]
    checked("git", "restore", "--source=" + ref, "--worktree", "--", *paths)
    checked("git", "diff", "--exit-code", ref, "--", *paths)
    messages = checked("cargo", "test", "--no-run", "--features", "capture", "--lib", "--release", "--locked", "--message-format=json-render-diagnostics")
    binaries = [m["executable"] for m in map(json.loads, messages.splitlines()) if m.get("executable") and m.get("profile", {}).get("test")]
    if len(binaries) != 1:
        sys.exit(f"Expected one test executable, got {binaries}")
    return shutil.copy2(binaries[0], temp / label)


def measure(binary):
    log = checked(binary, "compare_desktop_range_work", "--test-threads=1", "--nocapture")
    rows = {case: tuple(map(int, values)) for case, *values in re.findall(r"MEASURE (\w+) (\d+) (\d+) (\d+)", log)}
    if set(rows) != {"spinner", "one", "ten", "blinking", "typing"}:
        sys.exit("Incomplete series " + log[-500:])
    return rows


if __name__ == "__main__":
    assert checked("git", "rev-parse", "HEAD").strip() == source
    with test.open("ab") as handle:
        handle.write((lab / "scenes.rs").read_bytes())
    binaries = [build("before", base), build("after", source)]
    assert not checked("git", "diff", "--name-only", "HEAD", "--", "src/desktop/stage")
    out = Path(os.environ["GITHUB_WORKSPACE"]) / "bench-results.json"
    rows = []
    for i in range(8):
        pair = {}
        for index in ([0, 1] if i % 2 == 0 else [1, 0]):
            pair[index] = measure(binaries[index])
        if i:
            rows.append([pair[0], pair[1]])
            out.write_text(json.dumps(rows))
    for case in sorted(rows[0][0]):
        for metric, name in enumerate(("items", "thread_ns", "wall_ns")):
            values = [[r[case][metric] for r in pair] for pair in rows]
            a, b = map(statistics.median, zip(*values))
            print(case, name, a, b, "paired median %", round(statistics.median(100 * (y / x - 1) for x, y in values), 2))
    detail = checked(binaries[1], "a_settled_range_can_resume", "--test-threads=1", "--nocapture")
    print(detail)
    assert "1 passed" in detail
