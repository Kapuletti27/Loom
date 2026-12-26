"""Compare two pinned CFF implementations in isolated Release builds."""
from pathlib import Path
import os, subprocess, sys, hashlib, base64, re, json, statistics, math, shutil
here = Path(__file__).resolve().parent
os.chdir(here)
env = os.environ.copy()
env['SWIFT_DETERMINISTIC_HASHING'] = '1'
prefix = [] if os.name == 'nt' else ['docker','run','--rm','-i','--network','none','--user',f'{os.getuid()}:{os.getgid()}','-v', f'{here.parent}:{here.parent}', '-e','HOME=/tmp','-e','SWIFT_DETERMINISTIC_HASHING=1']
def command(cwd,*args):
    return [*prefix,'-w',str(cwd),os.environ['SWIFT_IMAGE'],*args] if prefix else list(args)
compiler = shutil.which('swiftc') if not prefix else 'swiftc'
version = subprocess.check_output(command(here, compiler, '--version'), text=True)
print(version, flush=True)
assert "6.4.4" in version
windows = os.name == 'nt'
rasterlib = "PathRaster.obj" if windows else "PathRaster.o"
exe = "bench.exe" if windows else "bench"
pins = json.loads(Path('source-pins.json').read_text())
for tag in ('base','head'):
    root = here.parent/tag/'packages'
    for name, expected in pins[tag].items():
        contents=(root/name).read_bytes()
        assert hashlib.sha1(b"blob %d\0"%len(contents)+contents).hexdigest()==expected,name
font=here.parent/"head/packages/SwiftMath/Sources/SwiftMath/Resources/latinmodern-math.otf"
def blob(path):
    data=path.read_bytes()
    return hashlib.sha1(b"blob %d\0"%len(data)+data).hexdigest()
assert blob(font)=="a7347598ae95228996976d803c0bfef2d5f3e37b"
test=(here.parent/"head/packages/DocumentXPC/Tests/DocumentPDFTests/PDFFontTests.swift").read_text(encoding="utf8")
for kind in ("compact","keyed"):
    (here/(kind+".bin")).write_bytes(base64.b64decode(re.search(r'let '+kind+r' = "([^"]+)"',test)[1]))
def release(tag):
    out=here/("bench-"+tag)
    (out/"cache").mkdir(exist_ok=True,parents=True)
    packages=here.parent/tag/"packages"
    pdf=packages/"DocumentXPC/Sources/DocumentPDF/PDFCompactFont.swift"
    platform=packages/"PlatformServices/Sources"
    formula=platform/"PlatformServices/OpenTypeFormulaFont.swift"
    raster=sorted(packages/k for k in pins[tag] if "/PathRaster/" in k)
    names=pdf.with_name("PDFNames.swift")
    ids="\n".join(f.name+" "+blob(f) for f in [pdf,names,formula,*raster])
    print(tag,ids,flush=True)
    def compile(label,*args):
        p=subprocess.run(command(out, compiler,"-swift-version","5","-module-cache-path","cache","-I",".","-parse-as-library","-whole-module-optimization","-O",*args),cwd=out,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        (out/(label+".log")).write_bytes(p.stdout)
        if p.returncode: raise RuntimeError(p.stdout.decode("utf8","replace")[-2300:])
    compile("raster","-emit-module","-emit-module-path","PathRaster.swiftmodule","-module-name","PathRaster","-c","-o",rasterlib,*[os.path.relpath(f,out) for f in raster])
    print(tag,"built PathRaster",flush=True)
    (out/"PDF.swift").write_bytes(pdf.read_bytes().split(b"final class PDFType1Font {")[0])
    compile("cases","-module-name","CFFBench","PDF.swift",os.path.relpath(names,out),os.path.relpath(formula,out),"../Support.swift","../Bench.swift",rasterlib,"-o",exe)
    print(tag,"built consumers",flush=True)
def start(tag):
    folder="bench-"+tag
    return subprocess.Popen(command(here,here/folder/exe,font,folder),env=env,cwd=here,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
def measure(child):
    child.stdin.write("go\n")
    child.stdin.flush()
    raw=child.stdout.readline()
    return list(map(int,raw.strip().split()))
def summarize(data):
    print("per load, microseconds: median [p25,p75] p95, head/base delta, median paired delta")
    def qt(a):return [round(u,2) for u in (statistics.median(a),*statistics.quantiles(a,n=4,method='inclusive')[::2],sorted(a)[math.ceil(.95*len(a))-1])]
    for i,(key,n) in enumerate((("otf",8),("otf-outlines",4),("pdf",5000))):
        x,y=([row[t][i]/(1000*n) for row in data] for t in ("base","head"))
        print(key,qt(x),qt(y),round(100*(statistics.median(y)/statistics.median(x)-1),2),round(100*(statistics.median(yi/xi for xi,yi in zip(x,y))-1),2),flush=True)

if __name__ == "__main__":
    for t in ("base","head"): release(t)
    data = []
    for block in range(6):
        tags=["head","base"] if block%2 else ["base","head"]
        procs={t:start(t) for t in tags}
        try:
            for j in range(-2,16):
                row={t:measure(procs[t]) for t in (tags if j%2==0 else tags[::-1])}
                assert len(row["base"])==len(row["head"])==5 and row["base"][3:]==row["head"][3:]
                assert all(v>0 for v in row["base"][:3]+row["head"][:3])
                if j>=0:
                    print("SAMPLE",block,j,json.dumps(row),flush=True)
                    data.append(row)
            old=Path("bench-base/glyphs.bin").read_bytes()
            assert len(old)>3515 and old==Path("bench-head/glyphs.bin").read_bytes()
            summarize(data[-16:])
        finally:
            for p in procs.values(): p.stdin.close()
            for p in procs.values(): assert p.wait(timeout=15)==0
    assert len(data)==96
    print("96 pairs over 6 independent process pairs, 2 warmups each")
    print("3515 matched names and IDs",hashlib.sha256(old).hexdigest())
    summarize(data)
