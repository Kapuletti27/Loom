"""Alternate equal-weight batches of original Telegram SVG path data on Windows."""
import hashlib
import json
import statistics
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB.parents[1]))
import os

REV = "f720127eac053b8f94ce6d7ecb68fbe5dd0fcf9b"


def corpus(root, pins):
    icon_root = root / "skins" / "tdesktop" / "icons"
    paths = sorted(icon_root.glob("*.svg"), key=lambda p: p.name)[::10]
    assert len(paths) == 32
    items = []
    for path in paths:
        data = path.read_bytes()
        oid = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        key = path.relative_to(root).as_posix()
        assert pins[key] == oid, key
        for element in ElementTree.fromstring(data).iter():
            if "d" in element.attrib:
                items.append(element.attrib["d"])
    return items


def run(source, rounds=11, candidate="head"):
    assert len(source) == 33 and sum(map(len, source)) == 24998
    path = LAB / "icons.json"
    path.write_text(json.dumps([dict(name=f"icon{i}", path=d, iterations=1200)
                                for i,d in enumerate(source)]), encoding="utf8")
    results = {k: [] for k in ["base", candidate]}
    checksums = {}
    env = os.environ.copy()
    for i in range(rounds):
        order = list(results)[::1 if i % 2 == 0 else -1]
        for side in order:
            cmd = LAB / "qa" / side / "parser.exe"
            lines = subprocess.check_output([cmd, path.name], env=env, cwd=LAB, text=True, timeout=90)
            times = {}
            for line in lines.splitlines():
                label, ns, checksum = line.split()
                assert checksums.setdefault(label, checksum) == checksum and label not in times
                times[label] = float(ns)
            assert len(times) == 2*len(source)
            results[side].append({group: sum(times[group + "-icon" + str(k)] for k in range(len(source)))/1000
                                  for group in ["core","compiler"]})
    for group in ("core", "compiler"):
        a,b = [[r[group] for r in results[k]] for k in results]
        print(group, *(round(statistics.median(x),2) for x in (a,b)), "us per corpus",
              "paired delta (%)", round(statistics.median(100*(y/x-1) for x,y in zip(a,b)),2))
    if rounds >= 7 and candidate == "head":
        pins = {k: json.loads((LAB / "qa" / k / "pins.json").read_text()) for k in results}
        (LAB / "icons-result.json").write_text(json.dumps(dict(revision=REV, pins=pins, samples=results), indent=2))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] != "-":
        source = corpus(Path(sys.argv[1]), json.loads((LAB / "icon-pins.json").read_text()))
    else:
        source = [r["d"] for r in json.loads((LAB / "paths.json").read_bytes())]
    run(source, int(sys.argv[2]) if len(sys.argv)>2 else 11, sys.argv[3] if len(sys.argv)>3 else "head")
