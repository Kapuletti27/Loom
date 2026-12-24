"""Reproduce the isolated Windows release measurements from a local Loom checkout."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys

here = Path(__file__).resolve().parent
repo = here.parent
base = "cc947ee444f7109db07153d394f7d21d23353214"
head = "4d8050c850a10559f6cf1a5edde3ec8b5e867016"
gif = "Devkit/media"
video = "Devkit/gpui/src/desktop"
reversed_cases = "mixed still quarter badge sample edges limits single tiny noise full flat large wide sticker screen".split()

def prepare(folder, kind, files):
    folder.mkdir(parents=True, exist_ok=False)
    for name in ("Cargo.toml", "Cargo.lock"):
        shutil.copyfile(here / f"{kind}-{name}", folder / name)
    for name in files:
        shutil.copyfile(here / name, folder / name)
    for side, rev in (("base", base), ("head", head)):
        paths = ([video+"/video.rs", video+"/video/tests.rs"] if kind == "nv12" else
                 [gif+"/src/"+name+".rs" for name in ("lib", "gif", "frames")] + [gif+"/fixtures/sample.gif"])
        for path in paths:
            content = subprocess.check_output(["git", "show", f"{rev}:{path}"], cwd=repo)
            target = folder / side / path
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(content)

def benchmark(kind, folder, verify_only):
    def run(*args, **options):
        subprocess.run(args, cwd=folder, check=True, **options)
    python = sys.executable
    if kind == "gif":
        prepare(folder, kind, ["check.py", "probe.rs"])
        (folder / "src").mkdir()
        (folder / "src/main.rs").write_text("fn main() {}\n", encoding="utf8")
        run("cargo", "fetch", "--locked", "--manifest-path", str(folder / "Cargo.toml"))
        for side in ("base", "head"):
            run(python, "-B", "check.py", side, ".")
        run(python, "-B", "check.py", "verify", ".", "--out", "verification.json")
        if not verify_only:
            for letter, extra in (("a", []), ("b", ["--cases"] + reversed_cases)):
                run(python, "-B", "check.py", "measure", ".", "--rounds", "24", "--out", f"series-{letter}.json", *extra)
    else:
        prepare(folder, kind, ["prepare.py", "bench.rs", "memory.rs"])
        run(python, "-B", "prepare.py", ".")
        os.environ["CARGO_TARGET_DIR"] = str(folder / "target")
        build = ["--locked", "--release", "--manifest-path", "probe/Cargo.toml"]
        skip = ["base::tests::a_", "head::tests::a_", "an_existing_file", "hevc_works", "frame_rates_are_kept", "every_frame_keeps", "small_videos_work"]
        run("cargo", "test", *build, "--", "--test-threads=1", "--nocapture", *[a for name in skip for a in ("--skip", name)])
        if not verify_only:
            run("cargo", "build", *build)
            for letter in "ab":
                with (folder / f"series-{letter}.csv").open("xb") as stream:
                    run(str(folder / "target/release/loom-video-check.exe"), "32", stdout=stream)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["gif", "nv12"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    os.environ["CARGO_INCREMENTAL"] = "0"
    benchmark(args.kind, args.output.resolve(), args.verify_only)
