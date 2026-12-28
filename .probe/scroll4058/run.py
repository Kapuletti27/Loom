import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import shutil
from statistics import median
import subprocess as sp
import sys
import time

"""Extend only the measure stream of the stock chat-list fixture. Never used for replay."""
from pathlib import Path
from statistics import median
from hashlib import sha256
import os,json,random,subprocess as sp,struct,math

WARM_IDLE=128
IDLE_STEPS=8192
IDLE_BLOCK=128
IDLE_ORDER=["AB","BA","BA","AB"]*34
def ensure(cond,field):
    if not cond:raise ValueError(field)
def fingerprint(v):return sha256(json.dumps(v,sort_keys=True).encode()).hexdigest()
def put(p,b):
    with p.open("xb") as out:out.write(b)
    ensure(p.read_bytes()==b,p)
def extended(bundle,out):
    original=(bundle/"hosts").read_bytes()
    b=(bundle/"projection").read_bytes()
    ensure(len(original)==43 and original[:10]==bytes.fromhex("27000000060600000003"),"unexpected header")
    ensure(struct.unpack_from("<qBdBd",original,10)==(5,4,420.,4,1360.),"viewport")
    ensure(int((bundle/"steps").read_text())==5,"stock events")
    offsets=[]
    up=0
    for i in range(10):
        size=struct.unpack_from("<I",b,up)[0]
        ensure(0<size<=len(b)-up-4,"packet size")
        offsets.append((up+4,size))
        up+=4+size
    ensure(up==len(b),"packet count")
    pos,n=offsets[-2]
    idle=b[pos:pos+10]
    ensure(n>=10 and idle==b"\x05\x04\x00\x00\x00idle\x00","expected idle with null argument")
    append=WARM_IDLE+IDLE_STEPS
    extra=struct.pack("<I",len(idle))+idle+struct.pack("<I",0)
    hosts=original[:10]+struct.pack("<q",5+append)+original[18:]
    stream=b+extra*append
    out.mkdir()
    put(out/"hosts",hosts)
    put(out/"projection",stream)
    return dict(hosts=sha256(hosts).hexdigest(),projection=sha256(stream).hexdigest(),
                kept_bytes=len(b),original=sha256(b).hexdigest(),append=append)
def inspect_idle(binary,bundle,out,env):
    cmd=[str(binary),str(bundle),"measure",str(out/"hosts"),str(out/"projection")]
    r=sp.run(cmd,env=env,cwd=out,input=b"\n",stdout=sp.PIPE,stderr=sp.PIPE,timeout=60)
    ensure(r.returncode==0 and not r.stderr,("process",r.returncode,r.stderr[:130]))
    lines=r.stdout.splitlines()
    initial=[b"open default",b"update",b"scrollIfPresent",b"frame",b"idle"]
    ensure(len(lines)==5+WARM_IDLE+IDLE_STEPS,"step count")
    data=[]
    for i,line in enumerate(lines):
        a,name,value=line.split(b"\t")
        ensure(int(a)==i and name==(initial[i] if i<5 else b"idle") and value.isdigit(),"operation")
        data.append(int(value))
    sample=data[5+WARM_IDLE:]
    ensure(len(sample)%IDLE_BLOCK==0 and min(sample)>=0 and sum(sample)>0,"durations")
    means=[sum(sample[i:i+IDLE_BLOCK])/IDLE_BLOCK for i in range(0,len(sample),IDLE_BLOCK)]
    return dict(first=data[4],steady=median(means),mean=sum(sample)/len(sample),
                p95blocks=sorted(means)[math.ceil(len(means)*.95)-1],maximum=max(sample),
                raw=sha256(r.stdout).hexdigest())
def report_idle(history,provenance):
    trimmed=history[8:]
    ensure(len(trimmed)==128 and ["".join(p) for p in history]==IDLE_ORDER,"order")
    answer={"fixture":provenance,"pairs":len(trimmed),"step_count":IDLE_STEPS,"block":IDLE_BLOCK,"warm":WARM_IDLE,
            "order":fingerprint(IDLE_ORDER),"observations":fingerprint(history)}
    for order in ["AB","BA","all"]:
        subset=[p for p in trimmed if order=="all" or "".join(p)==order]
        answer[order]={}
        for label in ("first","steady","mean","p95blocks","maximum"):
            a=[p["A"][label] for p in subset]
            b=[p["B"][label] for p in subset]
            diffs=[y-x for x,y in zip(a,b)]
            rand=random.Random(4058)
            draws=sorted(median(rand.choices(diffs,k=len(diffs))) for _ in range(3000))
            answer[order][label]=dict(A=median(a),B=median(b),delta=median(diffs),ci=[draws[74],draws[2924]],
                                      wins=sum(x<0 for x in diffs),ties=diffs.count(0),count=len(diffs))
    return answer
def collect_idle(exes,bundle,out,env,check=None):
    manifest=extended(bundle,out)
    history=[]
    with (out/"pairs.jsonl").open("xb") as f:
        for i,order in enumerate(IDLE_ORDER):
            if check:check()
            pair={a:inspect_idle(exes[a],bundle,out,env) for a in order}
            history.append(pair)
            f.write(json.dumps(pair).encode()+b"\n")
            f.flush()
    for name in ("hosts","projection"):
        ensure(sha256((out/name).read_bytes()).hexdigest()==manifest[name],"drift")
    result=report_idle(history,manifest)
    put(out/"result.json",json.dumps(result,sort_keys=True,indent=2).encode()+b"\n")
    return result


PIN = "0ae1d0a143ff31cea692c74ef369c832541242b7"
TREE = "ed5a369a2f330a4ad7d05d88559d5cb1d25975ad"
PATCH = "186ed39f449c9e8d49825297180f302db807e6f60e89674378b3763725d6ac55"
NEW = "72237d3a600a4c640b4f322f07502cf865040ba6"
EXIT = "rust/runtime/src/display/element_transition/exit_groups.rs"
HERE = Path(__file__).resolve().parent
ROOT = Path.cwd()
LOOM = ROOT / "Loom"
OUT = ROOT / "build"
WORK = ROOT / "variants"
BUNDLE = OUT / "list"
REC = OUT / "swift/release/loom-runtime-record"
FLAGS = ["--locked", "--offline", "--release", "-j", "3"]
MEM = ["VmRSS", "VmHWM", "RssAnon", "RssFile", "VmData"]
EXPECTED = ["open default", "update", "scrollIfPresent", "frame", "idle"]

def check(ok, why):
    if not ok:
        raise ValueError(why)

def filehash(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def oid(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()

def tag(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()

def save(path, value):
    with path.open("x") as f:
        json.dump(value, f, sort_keys=True)

def log(name, data):
    print("LOOM4058", name, json.dumps(data, sort_keys=True, allow_nan=False), flush=True)

def config():
    pins = json.loads((HERE / "sources.json").read_bytes())
    check(sp.check_output(["git", "rev-parse", "HEAD", "HEAD^{tree}"], cwd=LOOM).decode().splitlines() == [PIN, TREE], "revision")
    check(filehash(HERE / "change.patch") == PATCH, "patch digest")
    for n, sha in pins["files"].items():
        check(oid((LOOM / n).read_bytes()) == sha, n)
    return pins

def check_copy(folder, arm, spec):
    for n, sha in spec["files"].items():
        check(oid((folder / n).read_bytes()) == (NEW if arm == "B" and n == EXIT else sha), n)
    for item in spec["tools"]:
        check(filehash(folder / item["new"]) == item["sha"], item["new"])

def apply(folder, patch):
    for opts in (["--check"], []):
        sp.run(["git", "apply", "--whitespace=error-all", *opts, "-"], cwd=folder, input=patch, check=True)

def stage():
    spec = config()
    check(not sp.check_output(["git", "status", "--porcelain", "--untracked-files=all"], cwd=LOOM), "dirty")
    check(not (LOOM / ".gitmodules").exists() or not sp.check_output(["git", "submodule", "status"], cwd=LOOM), "submodules")
    WORK.mkdir()
    OUT.mkdir()
    for arm in "AB":
        target = WORK / arm
        shutil.copytree(LOOM, target, ignore=shutil.ignore_patterns(".git"), symlinks=True)
        for t in spec["tools"]:
            dst = target / t["new"]
            check(not dst.exists() and not dst.is_symlink(), "existing probe")
            shutil.copyfile(target / t["old"], dst)
            apply(target, t["patch"].encode())
        if arm == "B":
            apply(target, (HERE / "change.patch").read_bytes())
        check_copy(target, arm, spec)
    check(b"\nsource = " not in (LOOM / "rust/Cargo.lock").read_bytes(), "nonlocal dependency")
    log("inputs", [PIN, TREE, PATCH, spec["files"][EXIT], NEW, tag(spec)])

def exe(arm, name="proof-session"):
    return OUT / arm / "release" / name

def build():
    spec = config()
    check(REC.is_file(), "missing native recorder")
    for arm in "AB":
        src = WORK / arm
        check_copy(src, arm, spec)
        sp.run(["cargo", "build", *FLAGS, "--manifest-path", "rust/Cargo.toml", "-p", "loom-runtime",
                "--example", "proof-session", "--example", "whole_frame"], cwd=src, check=True,
               env=dict(os.environ, CARGO_TARGET_DIR=str(OUT / arm)))
        for name in ["proof-session", "whole_frame"]:
            path = exe(arm, name)
            built = path.parent / "examples" / name
            check(built.is_file() and not path.exists(), "missing or duplicate executable")
            shutil.copy2(built, path)
            log("release", [arm, name, path.stat().st_size, filehash(path)])
        check_copy(src, arm, spec)

def imports():
    sys.path.insert(0, str(LOOM / "rust/runtime-proof"))
    import bench
    import replay
    return bench, replay

def state():
    return {str(p.relative_to(ROOT)): filehash(p)
            for p in [*sorted(x for x in BUNDLE.rglob("*") if x.is_file()), REC,
                      *(exe(a, n) for a in "AB" for n in ("proof-session", "whole_frame"))]}

def command(arm, mode):
    return [exe(arm, "whole_frame"), BUNDLE, "measure", BUNDLE / "hosts", BUNDLE / "projection"]

def whole(arm, mode, env):
    return sp.check_output(command(arm, mode), env=dict(env, LOOM_WHOLE_FRAME_4058=mode),
                           input=b"\n", timeout=90).decode("ascii").splitlines()

def snapshots(lines):
    data = [s.split("\t") for s in lines if s.startswith("keys\t")]
    check(len(lines) == 305 and len(data) == 301, "snapshot count")
    states = []
    keys = []
    for i, row in enumerate(data):
        check(len(row) == 7, "row signature")
        v = list(map(int, row[1:6]))
        check(v[0] == i and v[2] == 40 * i and v[4] > 0, "offset or operations")
        states.append(v)
        keys.append(json.loads(row[6]))
    return states, keys

def verify():
    spec = config()
    bench, replay = imports()
    scene = LOOM / "Benchmarks/LoomLayoutBench/Scenes/Scenarios"
    sources = OUT / "sources"
    sp.run([REC, "generate", sources], check=True, timeout=360)
    for name in ["chatlist-live.loom", "kit.loom"]:
        shutil.copyfile(scene / name, sources / name)
    sp.run([REC, "prepare", sources / "chatlist-live.loom", BUNDLE], check=True, timeout=180)
    check(int((BUNDLE / "steps").read_text()) == 5, "stock steps")
    mock = json.loads((BUNDLE / "page.mock.json").read_bytes())
    check(len(mock["state"]["chats"]) == 3000, "expected three thousand rows")
    hosts = BUNDLE / "hosts"
    hosts.write_bytes(b"")
    with (BUNDLE / "projection").open("xb") as f:
        sp.run([REC, "project", BUNDLE, hosts], check=True, stdout=f, timeout=240)
    env = replay.host_environment(REC, BUNDLE, BUNDLE)
    states = {}
    for arm in "AB":
        check_copy(WORK / arm, arm, spec)
        with (BUNDLE / "projection").open("rb") as f:
            row = sp.check_output([exe(arm), BUNDLE, "project", hosts], stdin=f, env=env, timeout=240)
        check(list(map(int, row.decode().strip().split("\t")[:5])) == [5] * 5, "state/frame/display/access "+arm)
        states[arm] = snapshots(whole(arm, "keys", env))
    check(states["A"] == states["B"], "row signatures diverged")
    series, keys = states["A"]
    changes = sum(x != y for x,y in zip(keys, keys[1:]))
    check(0 < changes < 300, "row movement")
    log("checks", dict(steps=5, states=len(series), changes=changes, unchanged=300-changes, signature=tag(states["A"])))
    save(OUT / "ready.json", dict(states=series, hashes=state()))

def sample_memory(p):
    data = {}
    for line in Path("/proc", str(p.pid), "status").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in MEM:
            n, unit = value.split()
            check(unit == "kB", "memory unit")
            data[key] = 1024 * int(n)
    check(set(data) == set(MEM), "memory fields")
    return data

def memory(arm, env, states):
    proc = sp.Popen(command(arm, "memory"), env=dict(env, LOOM_WHOLE_FRAME_4058="memory"),
                    stdin=sp.PIPE, stdout=sp.PIPE, text=True)
    with proc:
        try:
            check(proc.stdout.readline().split("\t")[1] == "open default", "opening memory")
            rows = [sample_memory(proc)]
            proc.stdin.write("\n")
            proc.stdin.flush()
            for line in proc.stdout:
                if line.startswith("memory\t"):
                    check(list(map(int, line.split("\t")[1:])) == states[len(rows)-1], "memory signature")
                    rows.append(sample_memory(proc))
                    proc.stdin.write("ok\n")
                    proc.stdin.flush()
            check(proc.wait(timeout=60) == 0 and len(rows) == 302, "incomplete memory run")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    report = {}
    for name in MEM:
        report[name+"_open"] = rows[0][name]
        report[name+"_max"] = max(r[name] for r in rows)
        report[name+"_scroll"] = rows[-1][name] - rows[1][name]
    return report

def stats(values):
    xs = sorted(values)
    return [median(xs), xs[math.ceil(0.95*len(xs))-1], xs[-1]]

def timed(arm, env, states, bench):
    result = bench.measure_rust(exe(arm), BUNDLE, env)
    data = {}
    rows = [r.split("\t") for r in result]
    check([r[1] for r in rows] == EXPECTED and all(len(r)==4 for r in rows), "unexpected bench operations")
    for _,op,duration,rss in rows:
        data[op] = int(duration)
        check(data[op]>=0, op)
    data["rss"] = int(rows[0][3])
    check(data["scrollIfPresent"]>0 and data["rss"]>0, "invalid time or RSS")
    frames = whole(arm, "300", env)
    check(len(frames)==304, "missing frame")
    samples = []
    for step,line in enumerate(frames[2:-2], 1):
        row = line.split("\t")
        check(row[:2]==["2","scrollIfPresent"] and len(row)==9, "wrong command")
        ns,index,inst,first,last,revision,ops = map(int,row[2:])
        check([index,inst,last,revision,ops] == states[step] and first==states[step-1][2] and ns>0, "frame drift")
        samples.append(ns)
    data["typical"],data["p95"],data["worst"] = stats(samples)
    data["longest"] = max(samples)
    return data

def summarize(pairs, fields):
    rnd = random.Random(4058)
    output = {}
    for key in fields:
        a = [p["A"][key] for p in pairs]
        b = [p["B"][key] for p in pairs]
        deltas = [v-u for u,v in zip(a,b)]
        diff = dict(A=stats(a), B=stats(b), delta=median(deltas),
                    wins=sum(d<0 for d in deltas),ties=deltas.count(0))
        if all(x>0 for x in a) and key not in MEM and not any(key.startswith(s+"_") for s in MEM):
            gains = [100.0*(u-v)/u for u,v in zip(a,b)]
            draws = sorted(median(rnd.choices(gains,k=len(gains))) for _ in range(3000))
            diff["gain95"] = [round(x,3) for x in (draws[74],median(gains),draws[2924])]
        output[key] = diff
    return output

def measure():
    spec = config()
    ref = json.loads((OUT/"ready.json").read_bytes())
    check(state()==ref["hashes"], "input changed")
    bench, replay = imports()
    env = replay.host_environment(REC, BUNDLE, BUNDLE)
    check(state()==ref["hashes"], "cluster drift")
    models = [line.split(":",1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
              if line.startswith("model name")]
    allowed = sorted(os.sched_getaffinity(0))
    uname = platform.uname()
    log("system", dict(cpu=models[0] if models else uname.machine, arch=uname.machine,
        os=platform.freedesktop_os_release()["PRETTY_NAME"], kernel=uname.release, available=len(allowed)))
    check(len(allowed)>0,"no allowed CPU")
    os.sched_setaffinity(0, {allowed[-1]})
    orders = ["AB","BA","BA","AB"]
    inputs = ref["states"]
    pairs = []
    footprint = []
    start = time.monotonic()
    for k in range(8+256):
        order = orders[k%4]
        pair = {a:timed(a,env,inputs,bench) for a in order}
        if k>=8:
            pairs.append(pair)
        if k%64==7:
            log("progress", [k-7,round(time.monotonic()-start,1)])
    for k in range(32):
        footprint.append({a:memory(a,env,inputs) for a in orders[k%4]})
    check(state()==ref["hashes"],"fixture drift")
    for arm in "AB":
        check_copy(WORK / arm, arm, spec)
    log("observations",dict(pairs=len(pairs),frame_count=300,warmup=8,footprint=len(footprint),
          counts=tag([pairs,footprint]),units="ns and bytes",gain="positive means less time or memory"))
    log("total",summarize(pairs,[*EXPECTED,"rss","typical","p95","worst"]))
    for order in ["AB","BA"]:
        subset = [p for p in pairs if "".join(p.keys())==order]
        check(len(subset)==128,"unbalanced order")
        log(order,summarize(subset,["scrollIfPresent","typical","p95","worst"]))
    log("held",summarize(footprint,sorted(footprint[0]["A"])))
    log("peaks",{key:{a:max(p[a][key] for p in pairs) for a in "AB"} for key in ["longest","scrollIfPresent"]})

    log("steady",collect_idle({a:exe(a) for a in "AB"},BUNDLE,OUT/"steady",env))
    check(state()==ref["hashes"],"input changed after idle block")

CLIENT = "ec081298ffbcb2bdbbce276d9b92e568476ed71b"

def run_proof(label, program, args, codes):
    log("start", label)
    start = time.monotonic()
    log_path = OUT / (label+".log")
    with log_path.open("xb") as output:
        run = sp.run([sys.executable, "-Bu", LOOM/"rust/runtime-proof"/program, *args],
                     cwd=LOOM, stdout=output, stderr=sp.STDOUT, timeout=2400)
    log("process", [label, run.returncode, round(time.monotonic()-start, 2), filehash(log_path)])
    if run.returncode not in codes:
        log("diagnostic", log_path.read_bytes()[-1100:].decode(errors="replace"))
        raise RuntimeError(label)
    return run.returncode

def read_report(path):
    return list(map(json.loads, path.read_bytes().splitlines()))

def compare_projections():
    spec = config()
    client = ROOT/"telegram"
    check(sp.check_output(["git","rev-parse","HEAD"], cwd=client).decode().strip()==CLIENT, "client")
    check((client/"Telegram-Mac/en.lproj/Localizable.strings").is_file(), "language")
    check((client/"packages/LoomTelegram/Sources/LoomTelegram/Resources/contracts.json").is_file(), "profile")
    check(not sp.check_output(["git","status","--porcelain","--untracked-files=all"],cwd=client), "dirty client")
    for arm in "AB":
        check_copy(WORK/arm, arm, spec)
    base = ROOT/"out/proof/all"
    check(not base.exists(), "corpus reuse")
    log("disk GiB", shutil.disk_usage(ROOT).free // 2**30)
    sp.run(["cargo", "build", *FLAGS, "--manifest-path", "rust/Cargo.toml", "-p",
            "loom-runtime-proof", "--bin", "loom-runtime-proof"], cwd=LOOM, check=True,
            env=dict(os.environ,CARGO_TARGET_DIR=str(OUT/"reference")))
    proof = OUT/"reference/release/loom-runtime-proof"
    manifest = base/"results.jsonl"
    rc = run_proof("record","corpus.py",["all","--swift",REC,"--telegram",client,"--compare",proof], [0,1])
    cases = read_report(manifest)
    recorded = [c for c in cases if c["recorded"]]
    assertions = sum(len(c.get("assertions", [])) for c in cases)
    excluded = [c["page"] for c in cases if not c["recorded"]]
    pages = sum("/telegram/packages/" in c["page"] for c in recorded)
    log("corpus",dict(client=CLIENT,inputs=len(cases),recorded=len(recorded),telegram=pages,
        excluded=len(excluded),exclusion_digest=tag(excluded),assertions=assertions,code=rc,sha=filehash(manifest)))
    check(len(recorded)>1500 and pages>700, "incomplete input")
    opts = ["--manifest",manifest,"--swift",REC,"--locale-host",REC]
    run_proof("prepare","replay.py",[*opts,"--prepare-only"],[0])
    cache = base/"projection"
    prepared = read_report(cache/"prepared.jsonl")
    check(len(prepared)==len(recorded) and not any("error" in v for v in prepared), "incomplete preparation")
    reports = {}
    for arm in "AB":
        rc = run_proof("prepared-"+arm, "replay.py", [*opts,"--prepared","--rust",exe(arm)], [0,1])
        path = OUT/("report-"+arm+".jsonl")
        shutil.copyfile(cache/"results.jsonl",path)
        rows = read_report(path)
        check([item["bundle"] for item in rows]==[c["bundle"] for c in recorded], "page order")
        errors = sum("error" in x for x in rows)
        failed = sum(not x["same"] for x in rows)
        steps = {name:sum(x.get(name,0) for x in rows) for name in ("steps","state","frame","display","access")}
        log("raw-"+arm, dict(pages=len(rows),errors=errors,differing=failed,totals=steps,sha=filehash(path),code=rc))
        check(rc==int(failed>0) and steps["steps"]>100000 and errors==0, "incomplete comparison")
        reports[arm] = path
    a,b = [reports[x].read_bytes() for x in "AB"]
    if a!=b:
        delta = [(x.get("page"),y.get("page")) for x,y in zip(read_report(reports["A"]),read_report(reports["B"])) if x!=y]
        log("different", [len(delta),delta[:4]])
        raise ValueError("unmatched replay reports")
    log("identical",dict(sha=filehash(reports["A"]),size=len(a),reports=len(recorded),
                         claim="A and B reports match byte for byte. Swift differences are counted separately."))


if __name__=="__main__":
    check(sys.platform=="linux" and Path(os.environ["GITHUB_WORKSPACE"]).resolve()==ROOT,"runner")
    {"stage":stage,"build":build,"verify":verify,"measure":measure,"replay":compare_projections}[sys.argv[1]]()
