"""Verify the sole 38-selector candidate against both source receipts and the pinned on-disk files."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

SOURCE = {
    "status": "passed",
    "commit": "76bad87e2e3adab60a61ed7de56a36101eb74cf2",
    "mode": "candidate",
    "patch": "a52e19a9d0369355fd721e0e5c5ca42364487e0ac68eadaf19a5f9155819198f",
    "package_patch": "956b3e29006d77e2b39ee913da0a9c8c7c737580f4c69b7c500935198aeccae4",
    "package_blob": "eded00d2fdc1e503d80bf0424a9583cf0834f657",
    "fixture": "9c389f0c1ead1afead015616799df548129f8c2a5b332fda888d775a4d8465b0",
    "probe": "152bc0da2841ae25fa4e774f30f4ec1c33154c0ec899f707719f7d7538f9b25a",
    "probe_blob": "d6cf48ccab37d7dbf4b20b641b461abee38286ed",
    "focus_blob": "aeb5a8fa05510663a32d9154e21e895eeb9cff79",
    "lines": {
        "production": [
            127,
            117,
            10
        ],
        "request_tests": [
            82,
            92,
            -10
        ],
        "request": [
            209,
            209,
            0
        ]
    },
    "veto_reflow": "50c921624f0eba3be7ffa80e400f13b4cd6521ed77cc4d4fab8b54c0e677d36a"
}
GRAPH = {
    "removed": [
        "Loom2DPortableTests",
        "Loom2DTests",
        "Loom3DPhysicsTests",
        "Loom3DPortableTests",
        "Loom3DTests",
        "LoomAsepriteImportTests",
        "LoomAssetTests",
        "LoomAudioMixerTests",
        "LoomAudioPayloadTests",
        "LoomAudioTests",
        "LoomFuzzTests",
        "LoomGLTFTests",
        "LoomGameTests",
        "LoomLanguageServerTests",
        "LoomLayoutBenchTests",
        "LoomNavigationTests",
        "LoomSpellingTests",
        "LoomToolsPortableTests",
        "LoomUIPortableTests"
    ],
    "retained": [
        "LoomTests",
        "LoomUITests"
    ]
}
EXTRA = "LoomUITests.FocusableOptOutTests/testClearingFocusOnKeyboardEntryWinsOverThePendingButton"
PIN = "cbddffbad14301fce177972dee09101d2068a1c1be157b6134ae6dd8f9a2c2fc"


def require(value, message):
    if not value:
        raise ValueError(message)


def unique(items):
    obj = dict(items)
    require(len(obj) == len(items), "duplicate JSON key")
    return obj


def guard(out):
    def load(name, log=True):
        path = out / (name + ".json")
        require(path.is_file() and not path.is_symlink(), "missing " + name)
        row = json.loads(path.read_bytes(), object_pairs_hook=unique)
        require(row["status"] == "passed", name + " failed")
        if log:
            require(type(row["exit_code"]) is int and row["exit_code"] == 0 and re.fullmatch("[0-9a-f]{64}", row["log_sha256"]), name + " receipt")
        return row

    require(load("prepare", False) == dict(SOURCE, **GRAPH), "candidate inputs or graph")
    require(load("verify", False) == SOURCE, "candidate output")
    for name, key in (("Sources/LoomUI/Focus.swift", "focus_blob"), ("Package.swift", "package_blob"),
                      ("Tests/LoomUITests/FocusableOptOutTests.swift", "probe_blob")):
        data = Path(name).read_bytes()
        require(hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() == SOURCE[key], key)
    fixture = Path("Tests/LoomUITests/VirtualButtonResponderTests.swift").read_bytes()
    require(hashlib.sha256(fixture).hexdigest() == SOURCE["fixture"], "wrong fixture")
    reflow = Path("Tests/LoomUITests/VetoReflowTests.swift").read_bytes()
    require(hashlib.sha256(reflow).hexdigest() == SOURCE["veto_reflow"], "wrong veto reflow fixture")
    groups = load("discover")["tests"]
    expected = dict(core=12, detached=5, window=15, virtual=3, veto=1, reflow=2)
    require({g:len(v) for g,v in groups.items()} == expected, "missing group or wrong discovery count")
    matrix = {g:sorted(v) for g,v in groups.items()}
    sha = hashlib.sha256(json.dumps(matrix, sort_keys=True, separators=(",",":")).encode()).hexdigest()
    require(sha == PIN and EXTRA in matrix["window"], "selector remapping")
    seen = []
    for group, ids in matrix.items():
        receipt = load(group)
        require(sorted(receipt["tests"]) == ids, group + " filter")
        require(receipt["observed"] == {name:["passed"] for name in ids}, group + " incomplete passes")
        seen.extend(ids)
    require(len(set(seen)) == len(seen) == sum(expected.values()), "duplicate or missing test")
    tally = Counter(name.split(".",1)[0] for name in seen)
    require(tally == {"LoomTests":12, "LoomUITests":26}, "incomplete target coverage")
    print("FOCUS matrix passed", len(seen), "LoomTests", tally["LoomTests"],
          "LoomUITests", tally["LoomUITests"], sha)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    try:
        guard(args.out)
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        print("FOCUS matrix rejected")
        raise SystemExit(1)
