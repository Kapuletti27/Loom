"""Compare pixels, including two same-binary controls per sample, outside Arena."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys

from PIL import Image, ImageChops

HERE = Path(__file__).resolve().parent


def difference(a, b):
    if a.size != b.size:
        raise ValueError("image size changed")
    bands = ImageChops.difference(a, b).split()
    delta = bands[0]
    for band in bands[1:]:
        delta = ImageChops.lighter(delta, band)
    return {"count": a.width * a.height - delta.histogram()[0], "box": delta.getbbox()}


def capture(folder, doc, mode, args, name):
    app = folder / ("LoomDesktop.exe" if os.name == "nt" else "LoomDesktop")
    dest = doc.parent / f"{name}.png"
    subprocess.run([app, doc, "--theme", mode, *args, "--shot", dest],
                   cwd=folder, check=True, timeout=120)
    with Image.open(dest) as image:
        output = image.convert("RGBA")
    if len(output.getcolors(32) or []) in range(1, 32):
        raise ValueError("unexpectedly blank shot")
    return output


def fixed_sample(data):
    # Only the two time-driven examples of our own diagnostic document change.
    # Keep the animated original, the kit and the benchmark completely untouched.
    parts = data.splitlines()
    indices = [i for i, s in enumerate(parts) if "loading: true" in s or "upload:" in s]
    if len(indices) != 2:
        raise ValueError("diagnostic fixture changed")
    for index, start in zip(indices, ("0.005", "0.018")):
        parts[index] = ('        ZStack(alignment: .topLeading) { '
                        'Path("M30 1A29 29 0 1 1 30 59A29 29 0 1 1 30 1").contentMode("original")'
                        '.border(.accent, 2).lineCap("round").stroke(start: ' + start + ', end: 0.0333)'
                        '.frame(width: 60, height: 60) }.frame(width: 60, height: 60)'
                        '.replicate(count: 30, rotation: 12, delay: 0)')
    return "\n".join(parts) + "\n"


def main(base, head):
    out = Path("evidence").resolve()
    out.mkdir(exist_ok=True)
    shutil.copyfile("Benchmarks/LoomLayoutBench/Scenes/Scenarios/kit.loom", out/"kit.loom")
    live = out/"path-rings.loom"
    shutil.copyfile(HERE/live.name, live)
    fixed = out/"fixed.loom"
    fixed.write_text(fixed_sample(live.read_text(encoding="utf-8")), encoding="utf-8")
    results = {}
    exact = True
    for case, doc, steps in [("fixed", fixed, []), ("live", live, []),
                             ("250ms", live, ["--wait", "0.25"]),
                             ("1250ms", live, ["--wait", "1.25"])]:
        for theme in ("Day", "Night"):
            key = case + "-" + theme
            shots = {}
            for n, app in [("a1", base), ("b1", head), ("b2", head), ("a2", base)]:
                shots[n] = capture(app, doc, theme, steps, key + "-" + n)
            hashes = {k: hashlib.sha256(i.tobytes()).hexdigest() for k, i in shots.items()}
            diffs = {x+y: difference(shots[x], shots[y]) for x, y in
                     [("a1","a2"), ("b1","b2"), ("a1","b1"), ("a2","b2")]}
            results[key] = dict(hashes=hashes, diffs=diffs, size=shots["a1"].size)
            (out/"pixels.json").write_text(json.dumps(results, indent=2))
            print(key, "RGBA", hashes["a1"], json.dumps(diffs), flush=True)
            exact &= len(set(hashes.values())) == 1
        if results[case+"-Day"]["hashes"]["a1"] == results[case+"-Night"]["hashes"]["a1"]:
            raise ValueError("theme did not change")
    if not exact:
        raise SystemExit("At least one control or cross-build image differed")


if __name__ == "__main__":
    main(*(Path(p).resolve() for p in sys.argv[1:]))
