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

def revise(folder, variant):
    platform=folder/'packages'/'PlatformServices'/'Sources'
    file=platform/'PlatformServices'/'OpenTypeFormulaFont.swift'
    table=platform/'PathRaster'/'CFFCharset.swift'
    t=table.read_text()
    s=file.read_text()
    if 'zip' in variant:
        s=s.replace('    private let names: [String]\n','').replace('        names = outlines.names\n','')
        s=s.replace('names.enumerated().map { ($1, UInt16($0)) }','zip(outlines.names, 0..<UInt16(count))')
        s=s.replace('Int(glyph) < names.count ? names[Int(glyph)]', 'Int(glyph) < outlines.names.count ? outlines.names[Int(glyph)]')
    if 'reserve' in variant:
        s=s.replace('var characters: [UInt32: UInt16] = [:], next = 0','var characters = [UInt32: UInt16](minimumCapacity: glyphs), next = 0')
        t=t.replace('        while ids.count','        ids.reserveCapacity(glyphs)\n        while ids.count')
    if 'separate' in variant:
        t=t.replace('    @inlinable\n','')
    if 'inline' in variant:
        s=s.replace('    mutating func draw(_ command:', '    @inline(__always)\n    mutating func draw(_ command:')
    if 'operands' in variant:
        s=s.replace('            switch command {\n            case 32...246 where pen.stack.count < 48: pen.stack.append(command - 139)', '''            if (32...246).contains(command), pen.stack.count < 48 {
                pen.stack.append(command - 139)
                continue
            }
            switch command {''')
    if 'map' in variant:
        s=s.replace('    private let names: [String]\n','').replace('        names = outlines.names\n','')
        s=s.replace('names.enumerated().map { ($1, UInt16($0)) }','outlines.names.enumerated().lazy.map { ($1, UInt16($0)) }')
        s=s.replace('Int(glyph) < names.count ? names[Int(glyph)]','Int(glyph) < outlines.names.count ? outlines.names[Int(glyph)]')
    file.write_bytes(s.encode())
    table.write_bytes(t.encode())

if __name__ == "__main__":
    release("base")
    for variant in ["zip","zip-separate","zip-reserve","zip-reserve-separate","map-reserve","zip-reserve-inline","zip-separate-inline","zip-separate-operands"]:
        dest=here.parent/variant
        for name in pins["head"]:
            d=dest/'packages'/name
            d.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(here.parent/'head'/'packages'/name,d)
        pins[variant]=pins['head']
        revise(dest,variant)
        release(variant)
        data=[]
        for block in range(2):
            tags=["head","base"] if block%2 else ["base","head"]
            procs={t:start(variant if t=="head" else t) for t in tags}
            try:
                for j in range(-2,12):
                    row={t:measure(procs[t]) for t in (tags if j%2==0 else tags[::-1])}
                    assert len(row["base"])==len(row["head"])==5 and row["base"][3:]==row["head"][3:]
                    if j>=0: data.append(row)
                old=Path("bench-base/glyphs.bin").read_bytes()
                assert len(old)>3515 and old==(here/("bench-"+variant)/"glyphs.bin").read_bytes()
            finally:
                for p in procs.values(): p.stdin.close()
                for p in procs.values(): assert p.wait(timeout=15)==0
        print("RESULT",variant)
        summarize(data)
