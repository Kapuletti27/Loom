"""Isolated transparent PNG and WebP comparison on Windows, from a local Loom checkout."""
from pathlib import Path
import argparse
import csv
import hashlib
import math
import os
import shutil
import statistics
import subprocess
import sys

tools = Path(__file__).resolve().parent
repo = tools.parent
revisions = {"base": "29281507da76a0830c19baf67311002ab4de9eb9", "head": "d4e10c35c7578bfc106bffb060c5e72a9098792f"}
expected = {"base":"2e746bd513ec7ab45171a98a1c7d98bfc364ee0a","head":"763ebefe5c66f2dcbbea17ffaecf98565d9e4281"}
src = "Devkit/media/src/"

def read(side, name, digest):
    data = subprocess.check_output(["git", "show", revisions[side]+":"+src+name], cwd=repo)
    identity = hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    if identity != digest:
        raise ValueError((side,name,identity))
    return data.decode("utf8")

def module(lib):
    def section(a,b):
        start = lib.index(a)
        return lib[start:lib.index(b,start)]
    body = section("    fn open(", "    fn animation(")
    body = body.replace(section("        if data.starts_with(&[0x1f", "        let mut limits"),"")
    body = body.replace("            ImageFormat::Gif => gif::decode(data),\n","")
    checks = section("#[test]\nfn premultiplication_rounds_every_channel", "#[cfg(test)]\nmod malformed;") if "fn premultiplication_rounds_every_channel" in lib else ""
    return """use image::{ColorType, ImageDecoder, ImageFormat, ImageReader, Limits, metadata::Orientation};
use std::io::Cursor;
mod still;
""" + section("const MAX_INPUT:","fn read_bounded(")+section("#[derive(Clone, Copy)]\nstruct Size","enum Source {")+"""
enum Source { Pixels(Vec<u8>) }
""" + section("fn premultiply(", "    fn open(")+body+"""
}
pub fn open(bytes:&[u8])->Vec<u8>{
    let m=Media::open(bytes).unwrap();
    let Source::Pixels(result)=m.source;
    result
}
pub fn raw(pixels:&mut [u8]){premultiply(pixels)}
""" + checks

def summarize(files):
    values = {}
    for name in files:
        seen = set()
        with name.open(encoding="utf-8-sig") as stream:
            for row in csv.DictReader(stream):
                key = row["mode"],int(row["side"]),row["path"]
                pair = int(row["pair"])
                if not 1 <= pair <= 24 or (key,pair) in seen:
                    raise ValueError(name)
                seen.add((key,pair))
                values.setdefault(key,[]).append((int(row["base_ns"]),int(row["head_ns"])))
        assert len(seen)==504
    assert len(values)==21
    print("Input,side,operation,base_ms,head_ms,reduction_pct,p95_base_ms,p95_head_ms,wins,pairs")
    for key,pairs in values.items():
        assert len(pairs)==24*len(files)
        a,b = zip(*pairs)
        x,y = [statistics.median(v)/1e6 for v in (a,b)]
        p,q = [sorted(v)[math.ceil(.95*len(v))-1]/1e6 for v in (a,b)]
        print(*key,f"{x:.3f}",f"{y:.3f}",f"{(1-y/x)*100:.2f}",f"{p:.3f}",f"{q:.3f}",sum(v>w for v,w in pairs),len(pairs),sep=",")

def run(folder, verify_only):
    folder.mkdir(exist_ok=False, parents=True)
    root = folder/"src"
    root.mkdir()
    for filename in ("Cargo.toml","Cargo.lock"):
        shutil.copyfile(tools/("alpha-"+filename),folder/filename)
    shutil.copyfile(tools/"alpha-main.rs",root/"main.rs")
    for side in revisions:
        lib = read(side, "lib.rs", expected[side])
        (root/side).mkdir()
        (root/side/"still.rs").write_text(read(side,"still.rs","a874a187581d60911787ee526948e37aca1b0f1a"),encoding="utf8")
        (root/(side+".rs")).write_text(module(lib),encoding="utf8")
    env = dict(os.environ, CARGO_TARGET_DIR=str(folder/"target"), CARGO_INCREMENTAL="0")
    for cmd in ("test","build"):
        subprocess.run(["cargo",cmd,"--release","--locked"],cwd=folder,env=env,check=True)
        if verify_only:
            return
    paths = []
    for label in "abcdefgh":
        output = folder/("alpha-"+label+".csv")
        paths.append(output)
        with output.open("xb") as stream:
            subprocess.run([folder/"target/release/alpha-check.exe"]+(["reverse"] if label in "bcfh" else []),cwd=folder,stdout=stream,check=True)
    summarize(paths)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("directory",nargs="?",type=Path)
    parser.add_argument("--verify-only",action="store_true")
    options=parser.parse_args()
    if options.directory is None:
        summarize([tools/("alpha-"+k+".csv") for k in "abcdefgh"])
    else:
        run(options.directory.resolve(),options.verify_only)
