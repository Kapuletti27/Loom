"""Verify the sole 36-selector candidate against both source receipts and the pinned on-disk files."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

SOURCE = {
    "status": "passed",
    "commit": "8c351c890ac5a983086e147c1f193f2d594cef47",
    "mode": "candidate",
    "patch": "a34cc5f36b8eedf9ffb8c2e56c7c9b8279592c52c23603fe304ef2e475cafe1b",
    "veto": "24f5d0d1e8370ab30600136941950c69e38a3cf776e282d3fd22fbab9d6113c2",
    "package_patch": "956b3e29006d77e2b39ee913da0a9c8c7c737580f4c69b7c500935198aeccae4",
    "package_blob": "eded00d2fdc1e503d80bf0424a9583cf0834f657",
    "fixture": "9c389f0c1ead1afead015616799df548129f8c2a5b332fda888d775a4d8465b0",
    "probe": "152bc0da2841ae25fa4e774f30f4ec1c33154c0ec899f707719f7d7538f9b25a",
    "probe_blob": "d6cf48ccab37d7dbf4b20b641b461abee38286ed",
    "focus_blob": "4e003ed29b41c27e1ccd24b7710995921dc8d46a",
    "lines": {
        "production": [
            123,
            115,
            8
        ],
        "request_tests": [
            82,
            92,
            -10
        ],
        "request": [
            205,
            207,
            -2
        ]
    }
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
PIN = "33634d4e7dc9fcfeba4cb6c6660daa87835cc8312c44a733710d0f9fae6c0ee1"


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
    groups = load("discover")["tests"]
    expected = dict(core=12, detached=5, window=15, virtual=3, veto=1)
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
    require(tally == {"LoomTests":12, "LoomUITests":24}, "incomplete target coverage")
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
