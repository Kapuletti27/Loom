from collections import deque
import re
import sys

def report(path):
    tail, matches, seen = deque(maxlen=18), [], set()
    pattern = re.compile(r"error:|fatal:|error\[|exception|not found|Traceback|\.py.*, line [0-9]+|failed to|No such file|No space|missing|cannot |undefined |cannot find|requires |not installed|killed|signal [0-9]+|^error\b|returned non-zero|^Caused by:|EnvironmentError|^panic", re.I)
    with open(path, errors="replace") as log:
        for line in log:
            line = re.sub(r"\x1b\[[0-9;]*[mK]", "", line.strip())
            if not line or re.search(r"(?i)token[=:]|password|secret|cookie|authorization|://[^/ ]+@|credential|[Aa]ccess[_ -]?key|github_pat_|gh[pousr]_", line):
                continue
            line = re.sub(r"[^\x20-\x7e]", " ", line)
            line = re.sub(r"/home/runner/work/Loom/Loom/(client/)?", "", line)
            line = re.sub(r"[a-zA-Z0-9+/=_-]{65,}", "[long value]", line)
            if len(line)>580:
                line = line[:430] + " ... " + line[-130:]
            if pattern.search(line) and line not in seen and len(matches) < 50:
                matches.append(line)
                seen.add(line)
            tail.append(line)
    for title, lines in [("diagnostic",matches),("build tail",tail)]:
        for line in lines:
            print(title, "|", line.replace("::",": :"))

if __name__ == "__main__":
    report(sys.argv[1])
