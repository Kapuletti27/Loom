"""Isolated release build of Loom's GIF and frame modules, for Windows or Unix."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
from contextlib import ExitStack

HERE = Path(__file__).resolve().parent
CASES = dict(screen=3, sticker=4, wide=3, large=1, flat=3, full=1, noise=1,
             tiny=20, single=10, limits=3, edges=5, sample=100, badge=5, quarter=4, still=6, mixed=5)
EXE = ".exe" if os.name == 'nt' else ''
BLOBS = {"lib.rs":"2e746bd513ec7ab45171a98a1c7d98bfc364ee0a",
         "gif.rs":"eb5d44aa77ce4f69a23c8f0f03d9c790f7656d2e",
         "frames.rs":"c1bcc7baeb25afc06e7d24a42595ca54b8ead8ac"}

def blob(file):
    b = file.read_bytes().replace(b'\r\n',b'\n') if file.suffix == '.rs' else file.read_bytes()
    return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\x00'+b).hexdigest()

def harness(lib):
    def part(first, end):
        start = lib.index(first)
        return lib[start:lib.index(end, start)]
    return '\n'.join([
        '#![forbid(unsafe_code)]\n#![allow(dead_code)]\nmod frames;\nmod gif;\nuse frames::Frames;',
        part('const MAX_INPUT:', 'fn read_bounded('),
        part('#[derive(Clone, Copy)]\nstruct Size', 'enum Source {'),
        'enum Source { Frames(Frames), Pixels(Vec<u8>) }',
        part('fn premultiply(', 'impl Media {'),
        """impl Media {
    fn open(data: &[u8]) -> Option<Self> {
        if data.is_empty() || data.len() > MAX_INPUT || image::guess_format(data).ok()? != image::ImageFormat::Gif {
            return None;
        }
        gif::decode(data)
    }""",
        part('    fn animation(', '    fn sticker('),
        part('    fn index(', '    fn scaled('),
        """    fn take(&self, seconds: f64, _edge: u32) -> Option<(u32, u32, Vec<u8>)> {
        let index = self.index(seconds)?;
        let mut pixels = vec![0; self.size.bytes];
        let Source::Frames(frames) = &self.source else { return None };
        frames.render(index, &mut pixels);
        Some((self.size.width, self.size.height, pixels))
    }
}""",
        (HERE/'probe.rs').read_text(encoding="utf8"),
    ])

def build(root, side, fixture):
    source = root / side / 'Devkit/media/src'
    dest = root / 'probe'
    (dest/'src').mkdir(parents=True,exist_ok=True)
    (dest/'fixtures').mkdir(exist_ok=True)
    assert blob(fixture) == '29b50b040c8872e49d1905f596804ab097e73538'
    shutil.copyfile(fixture, dest/'fixtures/sample.gif')
    for file in ['Cargo.toml','Cargo.lock']:
        shutil.copyfile(HERE/file,dest/file)
    for name, tested in BLOBS.items():
        sha = blob(source/name)
        if side == "base" or name == "lib.rs":
            assert sha == tested, (name,sha)
        print(side,name,sha,flush=True)
    for name in ['frames.rs','gif.rs']:
        shutil.copyfile(source/name,dest/'src'/name)
    with (dest/'src/frames.rs').open('a', encoding='utf8') as ext:
        ext.write("""
impl Frames {
    pub(super) fn probe_stream(&self, out: &mut impl std::io::Write) {
        for p in &self.packed {
            out.write_all(&p.key.to_le_bytes()).unwrap();
            out.write_all(&[u8::from(p.needs_clear)]).unwrap();
            out.write_all(&(p.words.len() as u64).to_le_bytes()).unwrap();
            out.write_all(p.words.as_flattened()).unwrap();
        }
    }
    pub(super) fn probe_words(&self) -> usize {
        self.packed.iter().map(|p| p.words.len()).sum()
    }
}
""")
    (dest/'src/main.rs').write_text(harness((source/'lib.rs').read_text(encoding='utf8')), encoding='utf8')
    env = dict(os.environ, CARGO_TARGET_DIR=str(root/'target'), CARGO_INCREMENTAL="0")
    for step in ['test','build']:
        cmd = ['cargo',step,'--release','--offline','--locked']
        if step=='test':
            cmd.extend(['--','--skip','frames::tests::opened_clips_are_packed','--test-threads=1'])
        subprocess.run(cmd,cwd=dest,env=env,check=True)
    shutil.copyfile(root/'target/release'/('gif-check'+EXE),root/(side+'-check'+EXE))

def request(proc,msg):
    proc.stdin.write((msg+'\n').encode())
    proc.stdin.flush()
    line=proc.stdout.readline()
    if not line:
        raise RuntimeError((msg,proc.poll()))
    return line.decode().strip()

def verify(pair,case):
    meta=[request(p,'verify '+case) for p in pair]
    if meta[0]!=meta[1]:
        raise ValueError((case,'metadata or packed sizes differ',meta))
    stored=[int(line.split()[-1]) for line in meta]
    w,h,count,duration,size=map(int,meta[0].split()[:-1])
    todo=(w*h*4+8+11)*count+4*stored[0]
    digest=hashlib.sha256()
    while todo:
        size_in=min(todo, 524288)
        a,b=(p.stdout.read(size_in) for p in pair)
        if len(a)!=size_in or a!=b:
            raise ValueError(f'{case}: pixels, timestamps or packed stream differ at {todo} bytes from end')
        digest.update(a)
        todo-=size_in
    print(case,count,stored,flush=True)
    return dict(width=w,height=h,count=count,duration_us=duration,bytes=size,packed_words=stored,stream_sha256=digest.hexdigest())

def measure(pair,case,rounds):
    result=[[],[]]
    for i in range(rounds):
        for k in ([0,1] if i%2==0 else [1,0]):
            result[k].append(int(request(pair[k],f'time {case} {CASES[case]}')))
    b,h=[statistics.median(s)/1e6 for s in result]
    p95=[sorted(s)[math.ceil(.95*len(s))-1]/1e6 for s in result]
    wins=sum(x>y for x,y in zip(*result))
    gain=(1-h/b)*100
    print(f'{case} {b:.4f} -> {h:.4f} ms  {gain:+.2f}%  {wins}/{rounds}  p95 {p95[0]:.3f} -> {p95[1]:.3f}',flush=True)
    return dict(base_ns=result[0],head_ns=result[1],median_ms=[b,h],p95_ms=p95,gain_pct=gain,wins=wins,batch=CASES[case])

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['base','head','verify','measure'])
    parser.add_argument('root',type=Path)
    parser.add_argument('--fixture',type=Path)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--rounds',type=int,default=12)
    parser.add_argument('--cases',nargs='+',choices=list(CASES),default=list(CASES))
    args=parser.parse_args()
    root=args.root.resolve()
    if args.action in ('base','head'):
        return build(root,args.action,args.fixture or root/'base/Devkit/media/fixtures/sample.gif')
    if args.rounds<1 or not args.out or args.out.exists():
        parser.error("Use a fresh --out path and positive --rounds")
    with ExitStack() as stack:
        pair=[stack.enter_context(subprocess.Popen([str(root/(side+'-check'+EXE))],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE)) for side in ['base','head']]
        try:
            output={case:(verify(pair,case) if args.action=='verify' else measure(pair,case,args.rounds)) for case in args.cases}
        finally:
            for proc in pair:
                proc.stdin.close()
                if sys.exc_info()[0]:
                    proc.kill()
        for proc in pair:
            if proc.wait():
                raise RuntimeError('probe exited unsuccessfully')
    with args.out.open('x',encoding='utf8') as file:
        json.dump(output,file,indent=2)
        file.write('\n')

if __name__=='__main__':
    main()
