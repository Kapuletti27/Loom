import os, hashlib, statistics as st, json
from pathlib import Path
here = Path(__file__).resolve().parent
os.chdir(here)


def write(p,s): Path(p).write_text(s,encoding='utf-8')
def read(p):return Path(p).read_text(encoding='utf-8')
def desc(p):
    b=p.read_bytes()
    return hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()
def sources():
    source = """import Foundation
import PathRaster
typealias PDFColor = SIMD4<Float>
typealias SvgText = ArraySlice<UInt8>
"""
    hashes={}
    for name,swift in [('base','Old'),('candidate','New')]:
        root=Path('..')/name/'packages'
        pdf=root/'DocumentXPC/Sources/DocumentPDF/PDFCanvas.swift'
        svg=root/'Svg/Sources/Svg/SvgBlend.swift'
        for file in [pdf,svg]: hashes[str(file)]=desc(file)
        txt=read(pdf)
        code=txt[txt.index('enum PDFBlend:') if 'enum PDFBlend:' in txt else txt.index('typealias PDFBlend'):txt.index('final class PDFClip')]
        code+='\n'+txt[txt.index('    private static func put('):txt.index('    func lay(')]
        code+='\n'+'\n'.join(l for l in read(svg).splitlines() if not l.startswith('import '))
        code+="""
    private static func blend(_ ink: SIMD4<Float>, _ pixels: inout [UInt8], at index: Int, _ mode: SvgBlend = .normal) {
        if mode != .normal, pixels[index + 3] > 0 {
            let color = mode.mixed(ink, over: SIMD4(Float(pixels[index]), Float(pixels[index + 1]), Float(pixels[index + 2]), Float(pixels[index + 3])) / 255)
            for channel in 0 ..< 4 { pixels[index + channel] = UInt8(max(0, min(255, (color[channel] * 255).rounded()))) }
            return
        }
        let rest = 1 - ink.w
        for channel in 0 ..< 4 { pixels[index + channel] = UInt8(max(0, min(255, (ink[channel] * 255 + Float(pixels[index + channel]) * rest).rounded()))) }
    }


    @inline(never) static func pdfBytes(_ mode:PDFBlend,_ top:V,_ share:Float,_ bytes:[UInt8]) -> [UInt8] {
        var px=bytes
        if mode == .normal { put(top,share,&px,0) } else { put(top,share,mode,&px,0) }
        return px
    }
    @inline(never) static func svgBytes(_ mode:SvgBlend,_ top:V,_ bytes:[UInt8]) -> [UInt8] {
        var px=bytes
        blend(top,&px,at:0,mode)
        return px
    }
"""
        source+='\nenum '+swift+' {\n'+code+'\n}\n'
    print(json.dumps(hashes,indent=2))
    write('probe.swift',source+read('suite.txt'))

def report(text):
    rows={}
    for s in text.splitlines():
        if not s.startswith('pair '):continue
        _,k,i,x,y=s.split()
        group=rows.setdefault(k,[])
        assert len(group)==int(i)
        group.append([float(x),float(y)])
    results={}
    for k,v in rows.items():
        d=[(y/x-1)*100 for x,y in v]
        med=st.median; q=st.quantiles(d,n=4)
        data=dict(base=med(x for x,y in v),head=med(y for x,y in v),median=med(d),q1=q[0],q3=q[2],p95=st.quantiles(d,n=20)[18],ab=med([v for j,v in enumerate(d) if j%4 in (0,3)]),ba=med([v for j,v in enumerate(d) if j%4 in (1,2)]),pairs=len(d))
        results[k]=data
        print(k, *(round(x,3) for x in data.values()))
    write('times.json',json.dumps(results,indent=2))
if Path('bench.log').exists():
    report(read('bench.log'))
else:
    sources()
