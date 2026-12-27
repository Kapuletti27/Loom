import re
from pathlib import Path
import sys

def report(path):
    places, hints = set(), set()
    with open(path, errors="replace") as lines:
        for s in lines:
            m = re.search(r"/([A-Za-z0-9_.+-]{1,85}\.swift):(\d+):(\d+): error: (.*)",s)
            if m:
                msg = m[4]
                kind = next((k for k in ("cannot find", "has no member", "cannot convert", "inaccessible", "ambiguous", "must be", "no exact matches", "missing argument", "extra argument", "conform", "cannot infer", "not in scope", "expected", "does not match") if k in msg), "other")
                names = [n for n in re.findall(r"'([A-Za-z][A-Za-z0-9_.]{0,55})'", msg) if not any(p in n.lower() for p in ("token", "secret", "password"))]
                places.add((m[1],m[2],m[3],kind,tuple(names[:3])))
            for clue in ["No space left", "not found", "not installed", "killed", "link command failed", "failed to clone", "undefined symbol", "signal 9", "cannot open shared object", "missing required module", "failed to resolve", "Traceback", "requirements", "fatal error"]:
                if clue in s:
                    hints.add(clue)
            m = re.search(r"\b(test[A-Za-z0-9_]{5,100})[^\n]* failed",s)
            if m:
                hints.add(m[1])
    print("diagnostics:", *sorted(hints)[:20])
    for item in sorted(places)[:20]:
        print(*item)

if __name__ == "__main__":
    report(Path(sys.argv[1]))
