import os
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
base = target / "debug"
env["LD_LIBRARY_PATH"] = ":".join([str(base.resolve()), env["LOOM_HOST_LIBRARY"], env["CLIENT_CALLS_LIBRARY"], str(Path(engine)/"native/target/release")])
required = {"PeerModerationUI": "testAllOfferAndAuthorizationDecisionsMatchOriginal",
            "TelegramCoreBackend": "testReadsWithoutAHostStayEmpty", "AppWiring": "testStatisticsAndPermissionsStayWithTheOpeningPageAndAccount"}
if name == "AppWiring":
    args.extend(["--filter", "PageWiringTests"])
if name == "TelegramCoreBackend":
    args.extend(["--filter", "LoomEngineHooksTests|LoomTelegramReadModelsTests|PaidMessagePriceTests"])
path = Path(temp) / (name + ".log")
with path.open("w") as out:
    job = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1440x960x24 -nolisten tcp", *args],
                         env=env, stdout=out, stderr=subprocess.STDOUT)
passed = False
with path.open(errors="replace") as lines:
    for s in lines:
        if required[name] in s and "passed" in s:
            passed = True
        if "Executed " in s and "failures" in s:
            print(s[:130].rstrip())
print(name, "exit", job.returncode, required[name], "passed", passed)
if job.returncode or not passed:
    report(path)
    sys.exit(1)
