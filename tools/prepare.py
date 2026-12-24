"""Prepare a standalone offline Windows test crate from the two matching Loom snapshots."""
import hashlib
from pathlib import Path
import shutil
import sys

here = Path(__file__).resolve().parent
root = Path(sys.argv[1]).resolve()
dest = root / "probe"
src = dest / "src"
src.mkdir(parents=True,exist_ok=True)
shutil.copyfile(here / "Cargo.toml", dest / "Cargo.toml")
if (here / "Cargo.lock").exists():
    shutil.copyfile(here / "Cargo.lock", dest / "Cargo.lock")

def read(path, sha=None):
    code = path.read_text(encoding="utf-8")
    raw = code.encode()
    actual = hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    if sha and sha!=actual:
        raise ValueError((path,actual,sha))
    print(path.name, actual)
    return code

for side in ("base","head"):
    folder = root/side/"Devkit/gpui/src/desktop"
    body = read(folder/"video.rs","df507ea6ee5ba95a9d5553a9f16958d48699518c" if side=="base" else None)
    tests = read(folder/"video/tests.rs","17e33180134951c1ec67318cdc8488441155a27c" if side=="base" else None)
    for line in ["use loom_win32_shell::hello::ensure_apartment;", "use safer_ffi::prelude::*;", "#[derive_ReprC]", "#[ffi_export]", "    ensure_apartment();"]:
        body=body.replace(line+"\n","")
    body=body.replace("char_p::Ref<'_>", "&str").replace("c_slice::Ref<'_, u8>", "&[u8]")
    tests=tests.replace("use safer_ffi::char_p;\n","").replace("    ensure_apartment();\n","")
    tests=tests.replace("char_p::new(path.to_str().unwrap())","path.to_str().unwrap()")
    tests=tests.replace("text.as_ref(),","text,").replace(".as_slice().into()",".as_slice()")
    tests=tests.replace(".is_ok_and(|count| count > 0)", '.inspect_err(|e| eprintln!("codec query error {e:?}")).is_ok_and(|count| count > 0)')
    tests=tests.replace("        return;","        eprintln!(\"CODEC BRANCH SKIPPED at {}\", line!()); return;")
    body=body.replace("let result = write(id, &path, format, wanted);", 'let result = write(id, &path, format, wanted).inspect_err(|e| eprintln!("write: {e:?}"));')
    body=body.replace("let result = encode(id, &stream, format, wanted);", 'let result = encode(id, &stream, format, wanted).inspect_err(|e| eprintln!("encode: {e:?}"));')
    tests += "\n" + (here / "memory.rs").read_text(encoding="utf8")
    (src/side).mkdir(exist_ok=True)
    (src/side/"tests.rs").write_text(tests,encoding="utf8")
    body=body.replace("fn nv12(","pub(super) fn nv12(").replace("fn sample(","pub(super) fn sample(")
    (src/(side+".rs")).write_text(body,encoding="utf8")

shutil.copyfile(here/"bench.rs",src/"main.rs")
