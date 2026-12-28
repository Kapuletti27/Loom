"""Pinned inputs, exact XCTest discovery and serial Darwin XCTest receipts for #3433."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

CHECKS = Path(__file__).resolve().parent.parent
HEAD = "76bad87e2e3adab60a61ed7de56a36101eb74cf2"
PATCH = "9fdd0ee0dfb81a06bbd444a8ec1da6a1c4e99bf199060fbaeddb566ca089e8e3"
OUT = Path("Tests/LoomUITests/VirtualButtonResponderTests.swift")
EXTRA = "204010d091a6f35f1170ce206a7861d7bb468f86f418bf7e4b72f2c55bf9c39f"


def ids(cls, names):
    module = "LoomTests" if cls == "FocusTraversalTests" else "LoomUITests"
    return [f"{module}.{cls}/test{s}" for s in names.split()]


PROBE = "VirtualButtonResponderTests"
GROUPS = {
    "core": ids("FocusTraversalTests", """
        PagerUsesTheSelectedPageEvenThroughARepeatingGroup
        FocusedFieldUsesItsOwnIdOrTheNearestNamedAncestor
        AlternativeSelectionAndTabOptOutAreIndependent
        ControlsInsideATappableRowFollowTheRow
        ShiftTabVisitsTheRowsAndTheirControlsInReverse
        ViewsHiddenFromScreenReadersAreNotTabStops
        TheRingFollowsTheFramesAHostDraws
        AHiddenOrRemovedViewHasNoRing
        RevealUsesTheUpdatedInnerOffsetBeforeScrollingTheParent
        AButtonInAPinnedHeaderHasItsRingWhereTheHeaderIsDrawnAndNeedsNoScrolling
        TabEntersTheUnbuiltEndsOfAButtonList
        RowsOfAListAreVisitedInDocumentOrderHoweverTheyWereCreated
    """),
    "detached": ids("FocusTests", "TabCyclesControlsAndSpaceActivates")
        + ids("KeyRoutingTests", """
        TabActivatesOnlyTheChosenViewThatFitsAlternative
        ResizingReleasesFocusOnlyWhenTheAlternativeChanges
        DismissingTheFocusedButtonReleasesFocus HidingTheFocusedButtonReleasesFocus
    """),
    "window": ids("FocusableOptOutTests", """
        ClearingFocusOnKeyboardEntryWinsOverThePendingButton
        TabSkipsOptedOutControls TabSkipsDisabledViewsAndMovesOnFromOneThatBecameDisabled
        KeysRunTheRowAndEachControlInsideItSeparately AScreenReaderIsToldAboutEachFocusChange
        FocusChangesNameTheRowsThatScrollingCreated EnteringAFieldInsideARowIsNotAnnouncedAsTheRow
    """) + ids("TextInputResponderTests", """
        ContextRefreshLeavesFocusAndScrollWhereTheUserPutThem AutofocusAndTabSkipDisabledTextInputs
    """) + ids("PagerTests", "KeyboardFocusStaysOnTheSelectedPage")
        + ids("InteractionTests", """
        TabRevealsTheFocusedButtonThroughNestedScrollViews FocusRingFollowsTheFocusedButtonThroughScrollingAndReflow
    """) + ids("ScrollTargetsTests", "AFocusedButtonIsRevealedBetweenTheContentInsets")
        + ids("ListScrollTests", "ARowInUseStaysWhenItsListScrollsAway")
        + ids("FloatingLayoutTests", "PreviewLeavesKeysFocusAndHitsWithTheWindow"),
    "virtual": ids(PROBE, """
        TabAndBacktabRevealBothVirtualEndsInsideTheInsets
        AnUpdateThatHandsOffTheResponderCancelsThePendingReveal
        LogicalFocusChangeDuringLayoutWinsWithTheSameResponder
        RefreshingTheContextRestoresTheVisibleVirtualFocusRing
        LayoutAloneDoesNotInstallARingAndClearingFocusKeepsItHidden
    """),
    "veto": ids(PROBE, "RefusedResponderTransferDoesNotMoveFocusOrScrollToRow199"),
    "reflow": ids("VetoReflowTests", """
        VetoDuringForcedUpdateKeepsTheRingOnTheOriginalButton
        VetoRemovingTheOriginalButtonClearsFocusAndHidesTheRing
    """),
}


def require(ok, code):
    if not ok:
        raise ValueError(code)


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL).decode().strip()


def pinned(p, digest):
    data = (CHECKS / p).read_bytes()
    require(sha256(data).hexdigest() == digest, "digest")
    return data


REFLOW = "50c921624f0eba3be7ffa80e400f13b4cd6521ed77cc4d4fab8b54c0e677d36a"
REFLOW_OUT = Path("Tests/LoomUITests/VetoReflowTests.swift")
FOCUS = "Sources/LoomUI/Focus.swift"
FINAL = "f3f8a0e1b0349b722d41dc576ebf1ca642ab4303"
PACKAGE = "956b3e29006d77e2b39ee913da0a9c8c7c737580f4c69b7c500935198aeccae4"
ORIGINAL = "3999647d30cdfef785317ffadb70c85ea42a6f9e"
NARROW = "eded00d2fdc1e503d80bf0424a9583cf0834f657"
KEEP = {"LoomTests", "LoomUITests"}
REMOVED = set("""
LoomAsepriteImportTests LoomLayoutBenchTests Loom2DPortableTests Loom2DTests
Loom3DTests Loom3DPortableTests LoomSpellingTests LoomGLTFTests
LoomAudioPayloadTests LoomAudioMixerTests LoomAudioTests Loom3DPhysicsTests
LoomAssetTests LoomGameTests LoomNavigationTests LoomFuzzTests
LoomLanguageServerTests LoomToolsPortableTests LoomUIPortableTests
""".split())


def dump_package():
    try:
        return json.loads(subprocess.check_output(["swift", "package", "dump-package"], stderr=subprocess.DEVNULL))
    except (subprocess.CalledProcessError, ValueError):
        raise ValueError("package-dump")


def compare_packages(before, after):
    names = [target["name"] for target in before["targets"] if target["type"] == "test"]
    require(len(names) == len(set(names)) and set(names) == KEEP | REMOVED, "package-tests")
    expected = [target for target in before["targets"] if target["name"] not in REMOVED]
    require(after == dict(before, targets=expected), "package-graph")
    return {"removed": sorted(REMOVED), "retained": sorted(KEEP)}


def apply_checked(path, digest):
    data = pinned(path, digest)
    for flags in (["--check"], []):
        subprocess.run(["git", "apply", "--whitespace=error-all", *flags, "-"], input=data, check=True,
                       stderr=subprocess.DEVNULL)


PROBE_PATCH = "152bc0da2841ae25fa4e774f30f4ec1c33154c0ec899f707719f7d7538f9b25a"
PROBE_PATH = "Tests/LoomUITests/FocusableOptOutTests.swift"
PROBE_BEFORE = "8cfb65a73f8b0b5f53ca2bb6b34ed030271efa8e"
PROBE_AFTER = "d6cf48ccab37d7dbf4b20b641b461abee38286ed"
STATS = {
    "Devkit/desktop/Tests/LoomDesktopTests/DesktopStageTests.swift": [
        13,
        22
    ],
    "Devkit/desktop/Tests/LoomDesktopTests/KeyboardFocusTests.swift": [
        38,
        58
    ],
    "Sources/LoomCore/FocusTraversal.swift": [
        49,
        33
    ],
    "Sources/LoomCore/Runtime.swift": [
        12,
        0
    ],
    "Sources/LoomUI/Focus.swift": [
        38,
        41
    ],
    "Sources/LoomUI/Mac/LoomView.swift": [
        1,
        1
    ],
    "Sources/LoomUI/Renderer/DesktopStage.swift": [
        19,
        37
    ],
    "Sources/LoomUI/Renderer/KeyboardFocus.swift": [
        0,
        10
    ],
    "Sources/LoomUI/Renderer/Screen.swift": [
        16,
        7
    ],
    "Tests/LoomTests/FocusTraversalTests.swift": [
        31,
        12
    ]
}
COUNTS = {"production": [135, 129, 6], "request_tests": [82, 92, -10], "request": [217, 221, -4]}


def source_counts(files):
    require(set(files) == set(STATS), "request-scope")
    actual = {}
    for line in git("diff", "--no-ext-diff", "--no-textconv", "--numstat", "HEAD", "--", *sorted(files)).splitlines():
        added, removed, name = line.split("\t")
        actual[name] = [int(added), int(removed)]
    require(actual == STATS, "line-count")
    return COUNTS


def sources(mode, prepare):
    require(mode == "candidate", "mode")
    manifest = json.loads(pinned("port-76ba/manifest.json", "0cf2dbe62d15ca836218a20132d66d85877dea2ea41971121c88e334911f8f3c"))
    require(git("rev-parse", "HEAD") == manifest["head"] == HEAD, "head")
    require(git("rev-parse", "HEAD^{tree}") == manifest["tree"] == "ce1263daad256de69211acfec9698689dd29c9f6", "tree")
    require(git("rev-parse", "--show-prefix") == "", "root")
    require(git("diff", "--cached", "--name-only") == "", "index")
    patch = "port-76ba/direct-buttons.patch"
    pinned(patch, PATCH)
    body = pinned("native-parity/VirtualButtonResponderTests.swift", "059aac2460ebc4c0644313e41496d4085006bf5d176d90ac9c4e155a75789582")
    body += b"\n" + pinned("mac-check/SameResponder.swift", "ac62c6c200a888633a0a49235346b83ee52f3f5d66c8e9b12961d761617aae72")
    require(sha256(body).hexdigest() == EXTRA, "fixture")
    reflow = pinned("veto-reflow-28/VetoReflowTests.swift", REFLOW)
    files = manifest["blobs"]
    require(manifest["rebased"] == PATCH and files[FOCUS][1] == FINAL, "port")
    require(sys.platform == "darwin" and "GITHUB_WORKSPACE" in os.environ and
            Path.cwd() == Path(os.environ["GITHUB_WORKSPACE"]).resolve() / "Loom", "temporary-root")
    require(git("rev-parse", "HEAD:Package.swift") == ORIGINAL, "package-head")
    graph = {}
    if prepare:
        require(not git("status", "--porcelain", "--untracked-files=all", "--ignored"), "dirty")
        for path, (old, _) in files.items():
            require(git("hash-object", "--no-filters", path) == old, "base-blob")
        require(git("hash-object", "--no-filters", "Package.swift") == ORIGINAL, "package-input")
        require(git("hash-object", "--no-filters", PROBE_PATH) == PROBE_BEFORE, "case-input")
        apply_checked(patch, PATCH)
        apply_checked("reentrant-focus-case/reentrant.patch", PROBE_PATCH)
        before = dump_package()
        apply_checked("mac-focused-package/package.patch", PACKAGE)
        graph = compare_packages(before, dump_package())
        with OUT.open("xb") as stream:
            stream.write(body)
        with REFLOW_OUT.open("xb") as stream:
            stream.write(reflow)
    expected = set(files) | {"Package.swift", PROBE_PATH}
    require(set(git("diff", "--name-only", "HEAD").splitlines()) == expected, "scope")
    require(git("hash-object", "--no-filters", "Package.swift") == NARROW, "package-result")
    require(git("hash-object", "--no-filters", PROBE_PATH) == PROBE_AFTER, "case-result")
    others = git("ls-files", "--others", "--exclude-standard", "--", "Sources", "Tests").splitlines()
    require(set(others) == {OUT.as_posix(), REFLOW_OUT.as_posix()}, "extras")
    require(REFLOW_OUT.read_bytes() == reflow, "veto-reflow")
    require(OUT.read_bytes() == body, "fixture")
    for path, hashes in files.items():
        require(git("hash-object", "--no-filters", path) == hashes[1], "result-blob")
    return {"commit": HEAD, "patch": PATCH, "fixture": EXTRA, "mode": mode,
            "veto_reflow": REFLOW, "focus_blob": FINAL, "probe": PROBE_PATCH, "probe_blob": PROBE_AFTER,
            "package_patch": PACKAGE, "package_blob": NARROW, "lines": source_counts(files), **graph}


def discover(text, mode):
    require(not re.search(r"(?:^|\s)-module-name\s+Loom3DPortableTests\b", text), "unexpected-3d-tests")
    lines = Counter(line.strip() for line in text.splitlines())
    require(mode == "candidate", "mode")
    groups = GROUPS
    names = [name for tests in groups.values() for name in tests]
    require(len(set(names)) == len(names) == 40, "plan")
    require(all(lines[n] == 1 for n in names), "discovery")
    return groups


def pattern(group):
    return "^(" + "|".join(re.escape(s) for s in GROUPS[group]) + ")$"


CASE = re.compile(r"""^Test Case ['"](?:-\[([\w.]+) (\w+)\]|([\w.]+)[./](\w+))['"] (started|passed|failed|skipped)\b""")
SUMMARY = re.compile(r"^\s*Executed (\d+) tests?, (?:with (\d+) test[s]? skipped and |with (\d+) skipped and |with )(\d+) failures? \((\d+) unexpected\)")
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def locations(text):
    pattern = re.compile(r"^(.+?\.swift):([1-9]\d{0,5})(?::([1-9]\d{0,4}))?: (?:fatal )?error: (.*)$")
    kinds = {
        "missing-symbol": r"cannot find '(?:\w+)' in scope",
        "missing-type": r"cannot find type '(?:\w+)' in scope",
        "type-mismatch": r"cannot convert value|cannot assign value",
        "member": r"has no member",
        "availability": r"only available|is unavailable",
        "access": r"is inaccessible due to",
        "isolation": r"isolated|actor|Sendable",
        "argument": r"(?:extra|missing) argument|argument label",
        "module": r"no such module|failed to build module",
        "timed-out": r"unable to type-check",
        "ambiguous": r"ambiguous|could not be inferred",
        "assertion": r"XCTAssert|XCTUnwrap|failed -",
    }
    names = {p for p in git("ls-files", "--", "Sources", "Tests", "Plugins").splitlines()
             if re.fullmatch(r"[A-Za-z0-9_./+-]{1,220}\.swift", p)}
    names.update((OUT.as_posix(), REFLOW_OUT.as_posix()))
    approved = {str(Path.cwd() / p): p for p in names}
    approved.update({p: p for p in names})
    found = []
    for row in ANSI.sub("", text).splitlines():
        m = pattern.fullmatch(row.strip())
        if not m or m[1] not in approved:
            continue
        kind = next((key for key, part in kinds.items() if re.search(part, m[4])), "other")
        place = f"{approved[m[1]]}:{m[2]}:{m[3] or '0'} {kind}"
        if place not in found:
            found.append(place)
        if len(found) == 12:
            break
    return found


def check_command(text, status, fallback):
    if not status:
        return
    for pattern, code in [
        (r"unknown option|unexpected argument|unknown subcommand", "swiftpm-option"),
        (r"no space left on device", "disk"),
        (r"unable to find sdk|unable to load standard library|sdk is not supported", "sdk"),
        (r"plugin .*failed|plugin compilation failed|failed to build plugin", "plugin"),
        (r"linker command failed|undefined symbols|ld: ", "link"),
        (r"swiftcompile failed|\.swift:\d+:\d+: error:|emit-module command failed", "compile"),
        (r"signal \d+|segmentation fault|abort trap", "crash"),
    ]:
        if re.search(pattern, text, re.I):
            raise ValueError(code)
    raise ValueError(fallback)


def fixture_errors(text, record):
    if record is None:
        return
    hits = re.findall(r"(?:^|[/\\])VirtualButtonResponderTests\.swift:(\d{1,4})(?::\d{1,4})?: error:", ANSI.sub("", text), re.M)
    lines = sorted({int(n) for n in hits if 1 <= int(n) <= 157})
    if lines:
        record["fixture_lines"] = lines


def parse(text, names, status, record=None):
    fixture_errors(text, record)
    starts, ends = Counter(), Counter()
    aliases = {}
    for name in names:
        aliases[name] = name
        aliases[name.split(".", 1)[1]] = name
    totals = []
    for line in ANSI.sub("", text).splitlines():
        line = line.strip()
        if line.startswith("Test Case "):
            case = CASE.match(line)
            require(case, "case-format")
            cls, method, dotted, test, event = case.groups()
            key = aliases.get(f"{cls or dotted}/{method or test}")
            require(key, "unexpected-case")
            if record is not None and event != "started":
                record.setdefault("observed", {}).setdefault(key, []).append(event)
            if event == "started":
                starts[key] += 1
                require(starts[key] == 1, "duplicate")
            else:
                require(event == "passed", event)
                ends[key] += 1
                require(starts[key] == ends[key] == 1, "unpaired")
        elif line.startswith("Executed "):
            summary = SUMMARY.match(line)
            require(summary, "summary-format")
            count, skips, short, failures, unexpected = map(int, summary.groups("0"))
            require(skips + short + failures + unexpected == 0, "nonzero-summary")
            totals.append(count)
        elif re.search(r"\b(skipped|XCTSkip|expected failure|no matching test cases)\b", line, re.I):
            raise ValueError("skipped-or-expected")
    check_command(text, status, "exit")
    require(starts == ends == Counter(names), "missing-case")
    require(totals and totals[-1] == len(names), "summary")


def run():
    op, name, file, *args = sys.argv[1:]
    if op == "filter":
        print(pattern(name))
        return
    record = {}
    try:
        if op in ("prepare", "verify"):
            record = sources(name, op == "prepare")
        else:
            data = Path(args[0]).read_bytes()
            record.update(log_sha256=sha256(data).hexdigest(), exit_code=int(args[1]))
            text = data.decode("utf-8", errors="replace")
            if record["exit_code"]:
                record["sources"] = locations(text)
            if op == "discover":
                fixture_errors(text, record)
                check_command(text, record["exit_code"], "build-or-list")
                record["tests"] = discover(text, name)
            elif op == "cases":
                record["tests"] = GROUPS[name]
                parse(text, GROUPS[name], record["exit_code"], record)
            else:
                raise ValueError("operation")
        record["status"] = "passed"
    except (OSError, subprocess.CalledProcessError, ValueError) as err:
        code = str(err) if type(err) is ValueError else "source-or-io"
        record["status"] = code if re.fullmatch("[a-z-]+", code) else "invalid"
    with Path(file).open("x", encoding="utf8") as out:
        json.dump(record, out, indent=2, sort_keys=True)
    tests = record.get("tests", [])
    count = sum(map(len, tests.values())) if isinstance(tests, dict) else len(tests)
    print("FOCUS", op, name, record["status"], count)
    if "lines" in record:
        print("FOCUS Swift added removed delta", record["lines"])
    for test, events in record.get("observed", {}).items():
        if events != ["passed"]:
            print("FOCUS case", test, ",".join(events))
    for location in record.get("sources", []):
        print("FOCUS source", location)
    if "fixture_lines" in record:
        print("FOCUS fixture lines=" + ",".join(map(str, record["fixture_lines"])))
    if record["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    run()
