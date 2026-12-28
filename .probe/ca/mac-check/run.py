"""Local-only macOS 26 Intel baseline on a fresh archive of Loom 90edd97e."""
import argparse
import hashlib
import json
import math
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

BASE = "90edd97e475576f21543dc34e25371278a20f76a"
TREE = "1d27113d60186a65480d0fdbb46eb91336ed6d86"
HERE = Path(__file__).resolve().parent
PATCHES = {
    "plain-v2/plain.patch": "95de292497abb4fc3a96aa2e61ac5f944e5e556554771b5f4421bc0e19a68d7a",
    "memory/memory.patch": "fa8c895b5cd3706599973dc9e9f9530cd35066b53524367fd15b9b688fc9a960",
}
RESOURCES = {
    "chatlist-live.loom": "76e6ec695e8a914c659173bb486c81b8f992230f2a64695691e24ff6282813e0",
    "chat-fling-live.loom": "e603afc528eececa57ef1590b79b5f48aa2ad52e1b057968d905b18d5b815a3c",
    "kit.loom": "536cc47a678ae6a70d3b5940bd24a3673c71f29fb25e6ef878846183fb7285e6",
}
SCENES = {"chatlist-live": 21, "chat-fling-live": 1}
SYMBOLS = {"_loom_ca_open", "_loom_ca_present", "_loom_ca_slide", "_loom_bridge_free",
           "_loom_page_observe", "_loom_page_advance", "_loom_page_open_hosted"}


# Diagnostics are constructed from fixed identifiers only. Do not echo an exception or log line.
STAGE = "preflight"
COMPLETED = 0
SOURCES = {"main.swift"}
WINDOW_CODES = {20: "display-unavailable", 21: "window-number-unavailable",
                22: "physical-footprint-unavailable", 23: "counter-workload-invalid"}
SIGNALS = {-4: "illegal-instruction", -5: "trap", -6: "abort", -9: "killed", -11: "segmentation-fault"}
DIAGNOSTICS = (
    ("not recognized as a valid object", "invalid-object"),
    ("is not a valid object", "invalid-object"),
    ("unknown attribute", "unknown-llvm-attribute"),
    ("failed to parse", "parse-error"),
    ("invalid record", "invalid-llvm-record"),
    ("unknown option", "unknown-compiler-option"),
    ("unknown file type", "unknown-object-type"),
    ("malformed object", "invalid-object"),
    ("no space left on device", "disk-full"),
    ("permission denied", "permission-denied"),
    ("could not connect to windowserver", "window-server-unavailable"),
    ("failed to connect to windowserver", "window-server-unavailable"),
    ("only available in macos", "api-requires-newer-macos"),
    ("requires minimum deployment target", "deployment-target-too-old"),
    ("was built for newer", "deployment-target-too-old"),
    ("requires the libraries", "missing-platform-libraries"),
    ("unable to load standard library", "standard-library-unavailable"),
    ("unknown argument", "unknown-compiler-argument"),
    ("unsupported option", "unsupported-compiler-option"),
    ("no such module", "module-not-found"),
    ("could not build module", "module-build-failed"),
    ("missing required module", "required-module-missing"),
    ("unable to find utility", "tool-unavailable"),
    ("cannot find", "unresolved-name"),
    ("has no member", "member-not-found"),
    ("is inaccessible due to", "access-control"),
    ("ambiguous use", "ambiguous-reference"),
    ("cannot convert value", "argument-type-mismatch"),
    ("cannot infer", "type-inference"),
    ("generic parameter", "generic-parameter"),
    ("missing argument", "missing-argument"),
    ("extra argument", "extra-argument"),
    ("cannot be used", "invalid-use"),
    ("cannot call value", "not-callable"),
    ("type of expression is ambiguous", "type-inference"),
    ("undefined symbols", "undefined-link-symbol"),
    ("library not found", "link-library-missing"),
    ("framework not found", "link-framework-missing"),
    ("linker command failed", "link-failed"),
    ("signal 9", "killed"),
    ("no matching package", "offline-package-missing"),
    ("failed to run custom build command", "cargo-build-script"),
    ("requires rustc", "unsupported-rustc"),
    ("unexpected engine", "engine-mismatch"),
    ("process instruction counter unavailable", "instructions-unavailable"),
    ("non-increasing process instructions", "instructions-not-increasing"),
    ("darwin memory statistics unavailable", "memory-statistics-unavailable"),
    ("invalid process counters or incomplete sample", "invalid-sample"),
)
# A location may have a path prefix. Only basenames found in the pinned input tree are eligible.
LOC = r"(?:[^:\r\n]*/)?([A-Za-z0-9_][A-Za-z0-9_.+-]{0,63})"
SWIFT = re.compile(LOC + r":([1-9][0-9]{0,6}):([1-9][0-9]{0,4}): (?:fatal )?error: (.*)")
RUST = re.compile(r"--> " + LOC + r":([1-9][0-9]{0,6}):([1-9][0-9]{0,4})")


class Failure(Exception):
    def __init__(self, reason, code=2):
        super().__init__()
        self.reason, self.code = reason, code


def diagnostic(paths):
    fallback = None
    for path in paths:
        rust = None
        try:
            with path.open("rb") as stream:
                for raw in stream:
                    if len(raw) > 4096:
                        continue
                    line = raw.decode("utf-8", errors="replace").strip()
                    swift = SWIFT.fullmatch(line)
                    if match := re.match(r"error(?:\[(E[0-9]{4})\])?: ", line):
                        rust = match[1] or "rust-error"
                    message = (swift[4] if swift else line).lower()
                    category = next((tag for phrase, tag in DIAGNOSTICS if phrase in message), None)
                    if category and fallback is None:
                        fallback = category
                    if swift and swift[1].endswith(".swift") and swift[1] in SOURCES:
                        return f"{category or 'swift-error'} file={swift[1]} line={swift[2]} column={swift[3]}"
                    location = RUST.fullmatch(line) if rust else None
                    if location and location[1].endswith(".rs") and location[1] in SOURCES:
                        return f"{rust} file={location[1]} line={location[2]} column={location[3]}"
            if rust and rust.startswith("E"):
                return rust
        except OSError:
            continue
    return fallback or "command-failed"


def require(ok, message):
    if not ok:
        reason = re.sub(r"[^a-z0-9]+", "-", message.lower()).strip("-")
        raise Failure(reason[:64])


def sha(path):
    require(path.is_file() and not path.is_symlink(), "missing-file-or-symlink")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_resources(folder):
    for name, expected in RESOURCES.items():
        require(sha(folder / name) == expected, "fixture-mismatch")


def positive(x):
    return type(x) in (float, int) and math.isfinite(x) and x > 0


def summarize(data, scene, engine, mode):
    require(data.get("scene" if mode == "footprint" else "scenario") == scene and
            data["engine"] == engine and data["mode"] == mode and data["hz"] == 120 and
            data["warmup"] == 60, "unexpected run identity")
    if mode == "footprint":
        samples = data["frames"]
        require([s["tick"] for s in samples] == list(range(60, 560)), "memory ticks")
        snapshots = [s["snapshot"] for s in samples]
        for sample in [data["initial"], *snapshots]:
            require(all(positive(sample[k]) for k in ("physicalBytes", "liveBytes", "liveBlocks")), "bad heap sample")
        values = [s["physicalBytes"] for s in snapshots]
        peak = max(values)
        steady = sorted(values[-125:])[62]
        require(data["sampledPeakBytes"] == peak and data["last125MedianBytes"] == steady, "footprint summary")
        return {"samplePeakMiB": peak / 2**20, "last125MedianMiB": steady / 2**20,
                "finishMiB": values[-1] / 2**20, "liveHeapMiB": snapshots[-1]["liveBytes"] / 2**20,
                "liveBlocks": snapshots[-1]["liveBlocks"]}
    raise Failure("unexpected-profile-mode")


def bridge_members(library, output):
    import struct
    total = library.stat().st_size
    with library.open("rb") as archive:
        require(archive.read(8) == b"!<arch>\n", "expected-static-archive")

        def member(offset):
            require(8 <= offset <= total - 60 and offset % 2 == 0, "archive-member-offset")
            archive.seek(offset)
            header = archive.read(60)
            field = header[48:58].strip()
            require(len(header) == 60 and header[58:] == b"`\n" and field.isdigit(), "archive-header")
            size = int(field)
            require(0 < size <= total - offset - 60, "archive-size")
            name = header[:16].rstrip()
            if name.startswith(b"#1/"):
                require(name[3:].isdigit() and 0 < int(name[3:]) < size, "archive-long-name")
                length = int(name[3:])
                name = archive.read(length).rstrip(b"\0")
                size -= length
            return name, archive.tell(), size

        name, first, length = member(8)
        require(name in (b"__.SYMDEF", b"__.SYMDEF SORTED", b"__.SYMDEF_64", b"__.SYMDEF_64 SORTED"), "archive-index-format")
        integer = struct.Struct("<Q" if b"_64" in name else "<I")
        width = integer.size
        index = archive.read(length)
        require(len(index) == length >= 2 * width, "archive-index-size")
        count = integer.unpack_from(index)[0]
        require(count % (2 * width) == 0 and count <= length - 2 * width, "archive-index-entries")
        start = count + 2 * width
        size = integer.unpack_from(index, count + width)[0]
        require(size <= length - start, "archive-index-strings")
        targets = {s.encode("ascii") for s in SYMBOLS}
        found = {}
        for pos in range(width, count + width, 2 * width):
            key = integer.unpack_from(index, pos)[0]
            require(key < size, "archive-index-key")
            if not index.startswith(b"_loom_", start + key):
                continue
            end = index.find(b"\0", start + key, start + size)
            require(end != -1, "archive-index-name")
            symbol = index[start + key:end]
            if symbol in targets:
                found[symbol] = integer.unpack_from(index, pos + width)[0]
        require(found.keys() == targets, "missing-indexed-rust-symbols")
        selected = []
        for offset in sorted(set(found.values())):
            require(offset >= first + length, "archive-index-overlap")
            _, _, size = member(offset)
            obj = archive.read(size)
            require(len(obj) == size and size >= 32 and obj.startswith(b"\xcf\xfa\xed\xfe\x07\0\0\x01")
                    and obj[12:16] == b"\x01\0\0\0", "expected-x86-64-macho-object")
            path = output / f"bridge-{len(selected)}.o"
            with path.open("xb") as stream:
                stream.write(obj)
            selected.append(path)
        return selected


def bridge_definitions(text):
    names = {line.split()[-1] for line in text.splitlines()
             if re.fullmatch(r"\s*[a-fA-F0-9]+\s+[Tt]\s+_loom_[A-Za-z0-9_]+\s*", line)}
    require(SYMBOLS <= names, "missing-static-rust-symbols")


def main():
    global COMPLETED, STAGE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    require(sys.platform == "darwin" and platform.machine() == "x86_64", "requires macos-26-intel")
    src = args.checkout.resolve(strict=True)
    out = args.output.resolve()
    require(src != out and src not in out.parents and out != HERE and HERE not in out.parents, "use a separate output")
    require(re.fullmatch(r"[/A-Za-z0-9_.+-]+", str(out)), "use simple ASCII output path")
    os.umask(0o077)
    out.mkdir(mode=0o700)
    root = out / "archive" / "Loom"
    root.mkdir(parents=True)
    log = out / "logs"
    log.mkdir()
    env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "TMPDIR", "RUSTUP_HOME") if k in os.environ}
    env.update(PATH=f"/usr/bin:/bin:/usr/sbin:/sbin:{Path.home()}/.cargo/bin:/usr/local/bin",
               DEVELOPER_DIR="/Applications/Xcode_26.2.app/Contents/Developer", LANG="en_US.UTF-8",
               CARGO_HOME=str(out / "cargo"), CARGO_NET_OFFLINE="true", CARGO_BUILD_JOBS="3",
               RUSTUP_AUTO_INSTALL="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1",
               GIT_CEILING_DIRECTORIES=str(root.parent),
               LOOM_BENCH="1", LOOM_BACKEND="ca", TG_ISOLATED_PROFILE="bench")
    start = time.monotonic()

    def run(label, *argv, timeout=90, target=None, engine=None):
        global STAGE
        STAGE = label
        dest = target or log / (label + ".txt")
        child_env = env.copy()
        if engine:
            child_env["TG_RUST_UI"] = "1" if engine == "rust" else "0"
        with dest.open("xb") as stdout, (log / (label + ".err")).open("xb") as stderr:
            process = subprocess.Popen(argv, cwd=root, env=child_env, stdin=subprocess.DEVNULL,
                                       stdout=stdout, stderr=stderr, start_new_session=True)
            try:
                rc = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                raise Failure("timeout", 124)
        if rc:
            reason = WINDOW_CODES.get(rc) if label == "window-counter" else None
            if reason is None and label not in {"archive", "extract"}:
                reason = diagnostic([log / (label + ".err"), dest])
            if not reason or reason == "command-failed":
                reason = SIGNALS.get(rc, "command-failed")
            raise Failure(reason, rc)
        return "" if target else dest.read_text(errors="replace").strip()

    git = ["git", "-C", src]
    require(Path(run("toplevel", *git, "rev-parse", "--show-toplevel")).resolve() == src, "checkout root required")
    require(run("revision", *git, "rev-parse", "HEAD", "HEAD^{tree}").splitlines() == [BASE, TREE], "wrong revision")
    require(not run("status", *git, "status", "--porcelain=v1", "--ignored=matching", "-uall"), "checkout not pristine")
    patches = []
    for path, expected in PATCHES.items():
        patch = HERE.parent / path
        require(sha(patch) == expected, "patch-mismatch")
        patches.append(patch)
    archive = out / "source.tar"
    run("archive", *git, "archive", "--format=tar", BASE, target=archive)
    run("extract", "/usr/bin/tar", "-xf", archive)
    require(not (root / "../../rust/app/Cargo.toml").exists(), "client-override-present")
    require(sha(root / "Scripts/build-rust.sh") == "644e012df2c485e0565bc5b60ad0536613333e549204e362bd2f1c3f108a0938",
            "unexpected Rust build script")
    check_resources(root / "Benchmarks/LoomLayoutBench/Scenes/Scenarios")
    run("patch-check", "git", "apply", "--check", "--whitespace=error-all", *patches)
    for i, patch in enumerate(patches):
        run("patch" + str(i), "git", "apply", "--whitespace=error-all", patch)

    SOURCES.update(p.name for p in root.rglob("*") if p.suffix in (".swift", ".rs") and p.is_file())
    system = run("system", "sw_vers", "-productVersion")
    require(re.fullmatch(r"26\.[0-9]{1,2}(?:\.[0-9]{1,2})?", system) and run("vendor", "sysctl", "-n", "machdep.cpu.vendor") == "GenuineIntel", "requires Intel macOS 26")
    require(run("xcode", "xcodebuild", "-version").splitlines() == ["Xcode 26.2", "Build version 17C52"], "wrong Xcode")
    rust = run("rust", "rustc", "-vV")
    version = re.match(r"rustc (\d+)\.(\d+)\.(\d+)\b", rust)
    require(version and tuple(map(int, version.groups())) >= (1, 96, 0) and "host: x86_64-apple-darwin" in rust,
            "requires native rustc >=1.96")
    run("cargo", "cargo", "--version")
    run("swift", "xcrun", "swift", "--version")
    # This pin advertises macOS 10.13. Do not edit Package.swift or the target of the Rust bridge.
    require(".macOS(.v10_13)" in (root / "Package.swift").read_text(), "manifest-minimum-changed")
    sdk = run("sdk", "xcrun", "--sdk", "macosx", "--show-sdk-version")
    require(re.fullmatch(r"[0-9]{1,2}\.[0-9]{1,2}(?:\.[0-9]{1,2})?", sdk) and int(sdk.split(".")[0]) >= 14,
            "macos-sdk-below-14-or-unknown")
    target = "x86_64-apple-macosx14.0"

    def compiler_target(label, *flags):
        info = json.loads(run(label, "xcrun", "swiftc", *flags, "-print-target-info"))
        triple = info["target"]["triple"]
        require(re.fullmatch(r"x86_64-apple-macosx(?:[0-9]{1,2}(?:\.[0-9]{1,2}){0,2})?", triple),
                "unexpected-compiler-target")
        return triple

    default_target = compiler_target("target-default")
    selected_target = compiler_target("target-probe", "-target", target)
    require(selected_target in (target, target + ".0"), "swift-target-not-14")
    print(f"macOS SDK {sdk}, manifest 10.13, compiler default {default_target}, "
          f"Swift probe and SwiftPM override {target}", flush=True)
    run("probe-build", "xcrun", "swiftc", "-target", target, "-DLOOM_BENCH", "-package-name", "Loom",
        "Sources/LoomBenchSupport/Counters.swift", "Sources/LoomBenchSupport/DarwinCounters.swift",
        HERE / "main.swift", "-o", out / "probe", timeout=240)
    instruction_status = run("window-counter", out / "probe", timeout=20)
    require(instruction_status in ("retired", "unavailable"), "inconclusive process counter")
    counters = instruction_status == "retired"
    require(shutil.disk_usage(out).free >= 5 * 2**30, "less than 5 GiB free before build")
    print(f"ready: macOS {system}, Xcode 26.2, {version[0]}, WindowServer OK, counters {instruction_status}", flush=True)
    run("bridge", "/bin/bash", "Scripts/build-rust.sh", timeout=2700)
    run("bridge-check", "/bin/bash", "Scripts/build-rust.sh", "--check")
    library = root / "rust/target/release/libloom_bridge.a"
    require(library.is_file() and (library.parent / "libloom_bridge.d").is_file(), "missing Rust archive or dependencies")

    STAGE = "archive-index"
    members = bridge_members(library, out)
    bridge_definitions(run("member-symbols", "xcrun", "nm", "-arch", "x86_64", *members, timeout=180))
    print(f"bridge verified: {len(SYMBOLS)} definitions in {len(members)} native members", flush=True)
    swift = ["xcrun", "swift", "build", "-c", "release", "--scratch-path", ".build/bench"]
    flags = ["-Xswiftc", "-target", "-Xswiftc", target, "-Xswiftc", "-Xfrontend",
             "-Xswiftc", "-disable-round-trip-debug-types"]
    run("build", *swift, "--product", "LoomLayoutBench", "-j", "3", *flags, timeout=5400)
    binary = Path(run("bin", *swift, "--show-bin-path")).resolve()
    require(root in binary.parents, "unexpected binary location")
    exe = binary / "LoomLayoutBench"
    bridge_definitions(run("exe-symbols", "xcrun", "nm", "-arch", "x86_64", exe, timeout=180))
    require("libloom_bridge" not in run("links", "xcrun", "otool", "-L", exe), "dynamic Rust bridge")
    assets = [p for folder in binary.glob("*LoomBenchScenes.*") if folder.suffix in (".bundle", ".resources")
              for p in folder.rglob("Scenarios") if p.is_dir()]
    require(len(assets) == 1, "missing or ambiguous bundled scenarios")
    check_resources(assets[0])
    result = {"macOSSDK": sdk, "manifestMinimum": "10.13", "defaultSwiftTarget": default_target,
              "swiftTargetOverride": target, "base": BASE, "patches": PATCHES, "macOS": system, "Xcode": "26.2 (17C52)", "rust": version[0],
              "model": run("model", "sysctl", "-n", "hw.model"), "bridgeSHA256": sha(library), "exeSHA256": sha(exe),
              "instructionsAvailable": counters, "allocationsMeasured": False, "runs": {}}
    for scene in SCENES:
        for turn, order in enumerate((("swift", "rust"), ("rust", "swift"), ("rust", "swift"), ("swift", "rust")), 1):
            for engine in order:
                key = f"{scene}-footprint-{turn}-{engine}"
                path = out / (key + ".json")
                run(key, exe, "--memory4312", scene, engine, "footprint", path, timeout=150, engine=engine)
                data = json.loads(path.read_bytes())
                metrics = summarize(data, scene, engine, "footprint")
                result["runs"][key] = metrics
                COMPLETED += 1
                print(key, json.dumps({k: round(v, 4) for k, v in metrics.items()}), flush=True)
    require(COMPLETED == 16, "incomplete-profile")
    result["elapsedSeconds"] = round(time.monotonic() - start)
    with (out / "summary.json").open("x") as handle:
        json.dump(result, handle, indent=2)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never print an exception's arbitrary message or traceback, even for filesystem failures.
        if isinstance(exc, Failure):
            reason, code = exc.reason, exc.code
        elif isinstance(exc, OSError):
            reason, code = "os-error", exc.errno or 1
        else:
            reason, code = "invalid-output-or-driver-error", 1
        progress = "none" if not COMPLETED else f"partial-{COMPLETED}"
        raise SystemExit(f"mac-check stage={STAGE} code={code} reason={reason} measurements={progress}") from None
