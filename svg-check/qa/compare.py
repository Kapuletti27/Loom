"""Compare unmodified parser bodies across two Loom revisions with Swift -O on Windows."""
import argparse, hashlib, json, math, random, re, statistics, subprocess, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
ROOT = LAB.parents[1]
sys.path.insert(0, str(ROOT))
import os, shutil

PIN = "aaf46764e67d48be0bdedf11aa66b9e89e001fb7"
DEPS = {"Vector.swift": "dc04da78caafd733f951bc310ff4f1218cb84a13",
        "LoomGeometry.swift": "d5a25aaccf4590a2a13759432837fb36d15a1530",
        "CoreGraphicsBridge.swift": "7ba3389a5b49fa4f389b42d3802f4515de83196e"}
SOURCES = {"Sources/LoomCore/PathData.swift": "a6572ee65eed83c0deef23f99675d86f431cf9b0",
           "Sources/LoomCompiler/SVG.swift": "bde30a10e0c33b6ce294c370bde7b30175fe96fb"}
WORKLOAD = [
    ("icon", "M3.5 12 9 17.5 20.5 6M2 4H21V20H2z", 170000),
    ("mixed", "M12 18" + "h1v-2l1,1Q3 4 5 6t3-4c1 2 3 4 5 6S7 8 2 1z" * 256, 1450),
    ("cubic", "M0 0c" + "1.23 -4.1 5.6 -4.6 3.14 .01 " * 500, 2350),
    ("lines", "M0 0" + " 12 8 -4 1" * 900, 1700),
    ("arcs", "M0 0" + "a8 7 32 111 2" * 140, 1900)
]


def corpus():
    rng = random.Random(6325896)
    samples = ["", ",", "\t\r\n ", "Z", "zZZ", "zZ M1 1", "ZZ 1 2", "M1 2Z31", "M0 0zzzh-1",
               "M1 2ZZ?0 1", "M0 0Zb0 1", "M0 0ZL?", "m-0 -0 1 0", "M-0 -0H-0V-0", "M0 1zM.5 9ZZl9 3",
               "M1 2\fm3 4", "M23 , 8L+1E2-5E-1Z", "M0 0e3", "M0 0\0z", "M2 3a0 2 0 011 1",
               "M0 0a9 10 4 100 0", "M0 0a9 10 4 100 5z", "M1 1Q0 0 2 2T3 4t2-1t1-2",
               "M1 1C0 0 2 2 4 4S1 2 3 4s3-2 5 7zS1 2 3 4", "M999999999 0l2 3", "M1e308 0l1e308 0",
               "İ", "M0 0🛤️", "M0 0\nL1 2\t H1\r V2", "M0 0A.000001 1 50 0 1 6 9", "l1 2", "ZL1 2"]
    # Exercise every implicit-repeat transition and truncation with malformed close continuations.
    chunks = ["M1 2", "L-3 4", "H.5", "V.75", "C1 2 3 4 5 6", "S1 2 3 4", "Q9 8 7 6",
              "T5 3", "A7 9 47 1 0 5 2", "Z"]
    chunks += [s.lower() for s in chunks]
    for a in ["", "M1 -2", "M3 4Z", "m1 2zZ", "M3 4zM5 6z"] + ["M3 4" + c for c in chunks]:
        for b in chunks:
            samples.extend([a + b, a + b + " " + b[1:], a + b + " 1e2-0", a + b + "z" + b])
            for k in range(1, len(b)):
                samples.append(a + b[:k])
        for letter in "BeEeFxyz?\x00,!@#$%^&*()_+":
            samples.append(a + letter + "3 4")
    numbers = ["0", "-0", "+0", "-.0", ".", ".1", "-.5", "1", "-1", "1.", "1.1", "22.001", "1e0",
               "1E+1", ".6e-2", "1E0", "1e+", "1e", "1e-", "e2", "-99.6e-01", "99e-001", "1e+9",
               "1e+10", "1000000000", "1000000001", "-1000000000", "-1000000001", "9007199254740992",
               "1e-400", "1e400", "1e308", "1e-308", "0.000000000000000000001", "inf", "-NaN", "+", "-"]
    for prefix in ["M", "M-0 +0L", "M1 2Zs6 8 ", "M0 0q3 4 1 2t", "M0 0a1 2 3 01"]:
        for n in numbers:
            for sep in [" ", "", ",", "\t", "\r", "\n", "\f", "\v", ",,,"]:
                samples.append(prefix + n + sep + "-0")
    for x in ("0", "-0.0", "1", "-2", "1e-4", "5", "99999", "1e309"):
        for flags in ("00", "01", "10", "11", "1 1", "1,0", "0 2", "10.0", "12", "+0 1"):
            for target in ("0 0", "3 4", "-6.75 8", "-0 -0"):
                samples.append("M0 0a" + x + " -2 62 " + flags + target + "S3 4 5 6")
    for k in (65535, 65536, 65537):
        samples.append("M3 4" + " " * (k-4))
    samples.extend(["M1 2" + "l1 2" * 16383, "M1 2" + "l1 2" * 16384, "M0 0" + "z" * 65000])
    samples.extend(path for _, path, _ in WORKLOAD)
    valid_nums = ["0", "-0", "2.75", "3", "-4", ".8", "-1e2", "1.23456789", "-.01", "0004"]
    for i in range(12000):
        path = rng.choice(["M0 0", "m1 2", "M-0 4", "Z", "M0 0z", "M1 3 2 4"])
        for _ in range(rng.randint(1, 12)):
            chunk = rng.choice(chunks)
            if chunk[0] not in "Aa":
                chunk = chunk[0] + rng.choice([" ", ",", "  "]).join(rng.choices(valid_nums, k=len(chunk[1:].split())))
            path += chunk
            if len(chunk) > 1 and rng.random() < .24:
                path += " " + chunk[1:]
        if i % 3 == 0:
            k = rng.randrange(len(path))
            path = path[:k] + rng.choice(["?", "x", "e", "Z", "\f", "1", "@", ""]) + path[k+1:]
        if i % 7 == 0:
            path = path[:rng.randrange(len(path))]
        samples.append(path)
    return list(dict.fromkeys(samples))


def read(path, expected=None):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    sha = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    if expected and expected != sha:
        raise ValueError((path, sha, expected))
    return data.decode("utf8"), sha


def build(env, side):
    target = HERE / side
    target.mkdir(exist_ok=True)
    for name, sha in DEPS.items():
        data = read(HERE / name, sha)[0]
        if name == "Vector.swift":
            data = re.search(r"^public enum VectorVerb: UInt8 \{.*?^\}", data, re.M | re.S).group() + "\n"
        (target / name).write_text(data, encoding="utf8")
    pins = {}
    for name, sha in SOURCES.items():
        data, pins[name] = read(LAB / side / name, sha if side == "base" else None)
        if name.endswith("SVG.swift"):
            start = re.search(r"^(?:struct|extension) PathSink\b", data, re.M).start()
            end = data.index("\nprivate extension VectorContent", start)
            data = "import Foundation\nimport LoomCore\nimport LoomGeometry\n" + data[start:end]
        (target / Path(name).name).write_text(data, encoding="utf8")
    (target / "main.swift").write_bytes((HERE / "main.swift").read_bytes())
    compiler = shutil.which("swiftc")
    def run(*args):
        subprocess.run([compiler, "-swift-version", "5", "-package-name", "Loom",
                        "-O", "-whole-module-optimization", "-static", "-I", ".", *args],
                       env=env, cwd=target, check=True, timeout=150)
    def module(name, *files):
        run("-module-name", name, "-parse-as-library", "-emit-module", "-emit-module-path", name+".swiftmodule",
            "-c", "-o", name+".obj", *files)
    module("LoomGeometry", "LoomGeometry.swift", "CoreGraphicsBridge.swift")
    module("LoomCore", "PathData.swift", "Vector.swift")
    run("-module-name", "LoomCompiler", "main.swift", "SVG.swift", "LoomCore.obj", "LoomGeometry.obj", "-o", "parser.exe")
    print("compiled", side, pins, flush=True)
    (target / "pins.json").write_text(json.dumps(pins))
    return pins


def run_trace(env, side, samples):
    paths = HERE / "cases.json"
    paths.write_text(json.dumps(samples), encoding="utf8")
    p = subprocess.run([HERE / side / "parser.exe", paths.name], env=env, cwd=HERE, check=True, timeout=90, stdout=subprocess.PIPE)
    lines = p.stdout.splitlines()
    assert len(lines) == 4 * len(samples)
    counts = Counter()
    for j, line in enumerate(lines):
        i, variant, valid, *outputs = line.split(b"|")
        assert int(i) == j // 4 and variant == [b"core", b"compiler0", b"compiler1", b"compiler2"][j % 4]
        assert valid in (b"true", b"false")
        counts[(variant + b"-" + valid).decode()] += 1
    print(side, counts, hashlib.sha256(p.stdout).hexdigest(), flush=True)
    return lines


def check(env):
    cases = corpus()
    a = run_trace(env, "base", cases)
    b = run_trace(env, "head", cases)
    mismatch = [i for i in range(len(a)) if a[i] != b[i]]
    for j in mismatch[:7]:
        print(j, repr(cases[j//4][:180]), a[j][:280], b[j][:280])
    if mismatch:
        raise ValueError(f"{len(mismatch)} differences among {len(a)} outcomes")
    print(f"{len(cases)} distinct cases, {len(a)} identical outcomes", flush=True)
    return len(cases)


def bench(env, rounds):
    paths = HERE / "bench.json"
    paths.write_text(json.dumps([dict(name=name, path=path, iterations=n) for name,path,n in WORKLOAD]))
    rows = {side: {} for side in ["base", "head"]}
    checksums = {}
    for i in range(rounds):
        for side in (("base", "head") if i % 2 == 0 else ("head", "base")):
            data = subprocess.check_output([HERE / side / "parser.exe", paths.name], env=env, cwd=HERE, timeout=90, text=True)
            assert len(data.splitlines()) == 11
            for line in data.splitlines():
                name, ns, checksum = line.split()
                assert checksums.setdefault(name, checksum) == checksum
                assert 0 < float(ns) < math.inf
                rows[side].setdefault(name, []).append(float(ns))
        if i == 0:
            print({k: (round(v[0]),round(rows["head"][k][0])) for k,v in rows["base"].items()}, flush=True)
    stats = {}
    def p95(values):
        return sorted(values)[math.ceil(.95*len(values))-1]
    for k, a in rows["base"].items():
        b = rows["head"][k]
        assert len(a) == len(b) == rounds
        m1 = statistics.median(a)
        m2 = statistics.median(b)
        delta = 100 * (m2 / m1 - 1)
        paired = statistics.median(100 * (y / x - 1) for x,y in zip(a,b))
        stats[k] = {"before": m1, "after": m2, "change_pct": delta, "paired_pct": paired, "p95_before": p95(a), "p95_after": p95(b)}
        print(f"{k:18} medians {m1:9.1f} {m2:9.1f} {delta:+6.1f}% paired {paired:+6.1f}% p95 {p95(a):9.1f} {p95(b):9.1f}")
    return {"unit": "ns per path", "stats": stats, "raw": rows, "checksums": checksums}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=11)
    parser.add_argument("--reuse", action="store_true")
    opts = parser.parse_args()
    env = os.environ.copy()
    pins = {}
    for side in ["base", "head"]:
        if opts.reuse:
            pins[side] = json.loads((HERE / side / "pins.json").read_text())
            for name, digest in pins[side].items():
                read(LAB / side / name, digest)
        else:
            pins[side] = build(env, side)
    report = {"base": PIN, "swift": "6.4.4", "pins": pins, "cases": check(env)}
    if opts.rounds > 0:
        report.update(bench(env, opts.rounds))
    (HERE / "results.json").write_text(json.dumps(report, indent=2))
