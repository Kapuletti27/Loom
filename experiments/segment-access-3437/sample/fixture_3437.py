"""Synthetic input and pinned document adjustment for the TelegramHost sample."""
import argparse
import hashlib
import json
from pathlib import Path

PAGE_ID = "storage.usage"
CLIENT_SHA = "4c76a01fdffdc71329419d5edec51318032f5dc4"
DOCUMENT_BLOB = "9b9e0857d2edbd6e61db6e6506c81aa305fa7f39"
LIVE_DATA = 'state data = ["ready": false, "headerAppearance": 0, "peer": "", "avatar": "", "title": "", "cleared": false, "hasStats": false, "total": 0, "allTotal": 0, "device": 0, "categories": [], "limit": 0, "keep": ["privateChats": 2147483647, "groups": 2147483647, "channels": 2147483647, "stories": 2147483647], "exceptions": [], "tabs": [], "editing": false, "selecting": false, "selectedBytes": -1, "hasMessages": false, "hasPeers": false] from storageUsageScreen.state()'
FIXED_DATA = LIVE_DATA.removesuffix(" from storageUsageScreen.state()")

def row(with_media: bool) -> dict:
    keep = dict.fromkeys(("privateChats", "groups", "channels", "stories"), 86400)
    data = {"ready": True, "headerAppearance": 0, "peer": "7", "avatar": "",
             "title": "Sample storage", "cleared": False, "hasStats": False,
             "total": 0, "allTotal": 0, "device": 0, "categories": [], "limit": 32,
             "keep": keep, "exceptions": [],
             "tabs": ["peers", "media", "files"] if with_media else ["peers", "files"],
             "editing": False, "selecting": False, "selectedBytes": -1,
             "hasMessages": True, "hasPeers": True}
    return {"id": PAGE_ID, "state": {"peerId": "", "width": 600, "viewport": 800, "tab": "peers", "data": data}}

def git_blob(contents: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(contents)).encode() + b"\0" + contents).hexdigest()

def patch_document(source: bytes) -> bytes:
    if git_blob(source) != DOCUMENT_BLOB:
        raise ValueError("document must match the pinned loom commit")
    old, new = LIVE_DATA.encode(), FIXED_DATA.encode()
    if source.count(old) != 1:
        raise ValueError("expected a single live storage state binding")
    return source.replace(old, new, 1)

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["pages", "patch"])
    parser.add_argument("path", type=Path, nargs="?")
    opts = parser.parse_args()
    if opts.mode == "pages":
        for state in (True, False):
            print(json.dumps(row(state), ensure_ascii=False, sort_keys=True))
    else:
        if opts.path is None or opts.path.name != "storage.usage.loom":
            parser.error("specify a disposable storage.usage.loom")
        opts.path.write_bytes(patch_document(opts.path.read_bytes()))

if __name__ == "__main__":
    main()
