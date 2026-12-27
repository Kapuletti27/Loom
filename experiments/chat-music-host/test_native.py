"""Stage exactly the native products needed by the Swift package runners."""
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path("packages/TelegramHost").resolve()))
import build

engine = Path(sys.argv[1]).resolve()
assert build.SYSTEM == "Linux" and build.ROOT == Path.cwd()
jobs = 4
build.run("cargo", "build", "--release", "--jobs", jobs, "--target-dir", engine / "native/target", cwd=engine / "native")
build.window_library(jobs)
window = build.LIBRARY / "libloom_gpui.so"
exports = set(x.split()[-1] for x in subprocess.check_output(["nm", "-D", "--defined-only", window], text=True).splitlines() if x.strip())
needed = {"loom_bridge_free", "loom_bridge_read", "telegram_video_trim_step", "telegram_movie_header", "telegram_qr_version", "telegram_webp_encode"}
if needed - exports:
    sys.exit("Missing window exports " + str(sorted(needed - exports)))
build.call_engine(jobs)
build.rust_library("speech-native/speech-native/build.sh", "telegram_speech", "third-party/speech-native", build.ROOT / "third-party/speech-native", build.ROOT / "core-xprojects/speech-native/build")
build.rust_library(*build.BRIDGE)
for script, name, sources, inside in build.MEDIA_LIBRARIES:
    build.rust_library(script, name, sources, inside=inside)
build.build_ffmpeg(jobs)
print("Native dependencies ready. Verified", len(needed), "exports in", window.name)
