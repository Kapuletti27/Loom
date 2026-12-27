import os
import re
from pathlib import Path
import subprocess
import sys

from diagnose import report

engine, temp, name = sys.argv[1:]
sys.path.insert(0, str(Path("packages/TelegramHost").resolve()))
import build
env = os.environ.copy()
env.update(build.variables(Path(engine)))
target = build.PACKAGE / ".build"
mode = build.app_information(build.PACKAGE, "Debug")["SOURCE"]
args = ["swift", "test", "--package-path", "packages/" + name, "--scratch-path", str(target),
        "--jobs", "4", "--configuration", "debug", "--manifest-cache", "none",
        "-Xswiftc", "-D" + mode, "-Xswiftc", "-use-ld=lld", "-Xlinker", "-z", "-Xlinker", "nostart-stop-gc",
        "-Xlinker", "-lfreetype", "-Xlinker", "-lfontconfig"]
# TelegramRust omits its standalone link when TELEGRAM_ENGINE is set.
# Point test executables at the same combined window library as the app.
window = Path(env["LOOM_HOST_LIBRARY"]) / "libloom_gpui.so"
assert window.is_file()
args.extend(["-Xlinker", str(window)])
base = target / "debug"
env["LD_LIBRARY_PATH"] = ":".join([str(base.resolve()), env["LOOM_HOST_LIBRARY"], env["CLIENT_CALLS_LIBRARY"], str(Path(engine)/"native/target/release")])
selected = {"TelegramMedia": {"AudioQueueTests", "AudioMetadataAndArtworkTests"},
            "FeatureScreensUI": {"AudioPlaybackSnapshotTests"}}
required = set()
for test in (Path("packages") / name / "Tests").rglob("*.swift"):
    if name in selected and test.stem not in selected[name]:
        continue
    required.update(re.findall(r"^\s*func (test[A-Za-z0-9_]+)\(\)", test.read_text(), re.MULTILINE))
assert len(required) >= {"TelegramMedia": 5, "FeatureScreensUI": 3}[name]
if name in selected:
    args.extend(["--filter", "|".join(sorted(selected[name]))])
path = Path(temp) / (name + ".log")
with path.open("w") as out:
    job = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1440x960x24 -nolisten tcp", *args],
                         env=env, stdout=out, stderr=subprocess.STDOUT)
passed = set()
with path.open(errors="replace") as lines:
    for s in lines:
        if "Test Case " in s and " passed " in s:
            passed.update(re.findall(r"\btest[A-Za-z0-9_]+\b", s))
        if "Executed " in s and "failures" in s:
            print(s[:130].rstrip())
        if " error: " in s or "Fatal error" in s or "failed" in s:
            for source, lineno in re.findall(r"([A-Za-z0-9_+.-]{1,80}\.swift):(\d+)", s):
                failure = next((t for t in ("XCTAssertEqual", "XCTAssertTrue", "XCTAssertFalse", "XCTUnwrap",
                                  "XCTAssertNil", "XCTAssertNotNil", "XCTAssert", "Asynchronous wait failed",
                                  "precondition", "Fatal error", "Unexpectedly found nil") if t in s), "other")
                print("test diagnostic:", source, lineno, failure)
        if "Test Case " in s and " failed " in s:
            print("Failed:", *re.findall(r"\btest[A-Za-z0-9_]+\b", s))
print(name, "exit", job.returncode, "passed", len(required & passed), "of", len(required))
if job.returncode or required - passed:
    print("Missing test passes", *sorted(required - passed)[:10])
    report(path)
    sys.exit(1)
