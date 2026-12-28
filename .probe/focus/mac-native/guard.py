"""Verify the sole 40-selector candidate against both source receipts and the pinned on-disk files."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

SOURCE = {
    "status": "passed",
    "commit": "5c222adda12d070c1db48aa6eb65b62ca1d5fc55",
    "mode": "candidate",
    "patch": "8927e75727ea9443e4c71e9eef032533af452af5635a1e12eaf769b333abe39a",
    "package_patch": "956b3e29006d77e2b39ee913da0a9c8c7c737580f4c69b7c500935198aeccae4",
    "package_blob": "eded00d2fdc1e503d80bf0424a9583cf0834f657",
    "fixture": "204010d091a6f35f1170ce206a7861d7bb468f86f418bf7e4b72f2c55bf9c39f",
    "probe": "4754a5d783163f2ab40160c970beba9cadee2a82b02b1bb6c41da1590b4c44e4",
    "probe_blob": "98a47dcf3c7b25eb6c46cb7e41e0e8916b674f7b",
    "focus_blob": "f3f8a0e1b0349b722d41dc576ebf1ca642ab4303",
    "lines": {
        "production": [
            135,
            129,
            6
        ],
        "request_tests": [
            82,
            92,
            -10
        ],
        "request": [
            217,
            221,
            -4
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
PIN = "ffc77f21def309b79bbceab9980ec19636b1e5c5da56f8b6c4cf54bbc6db73a9"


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
    expected = dict(core=12, detached=5, window=15, virtual=5, veto=1, reflow=2)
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
    require(tally == {"LoomTests":12, "LoomUITests":28}, "incomplete target coverage")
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
