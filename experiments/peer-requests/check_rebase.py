import difflib
import subprocess
import sys

def git(*args):
    return subprocess.check_output(["git", *args], text=True)

def paths(base, tip):
    return git("diff", "--name-only", base, tip).splitlines()

def edits(base, tip):
    assert git("rev-parse", tip + "^").strip() == base
    result = []
    for path in paths(base, tip):
        original, changed = [git("show", commit + ":" + path).splitlines(True) for commit in (base, tip)]
        result.extend(line for line in difflib.unified_diff(original, changed, path, path) if line.startswith(("-", "+")))
    return "".join(result)

original, tested, current, rebased = sys.argv[1:]
assert len(paths(original, tested)) == 14 and paths(original, tested) == paths(current, rebased)
before = edits(original, tested)
for part in (", .createCommunity(let inputPeerId, _, _), .setCommunityAdmin(let inputPeerId, _, _)",
             ", .moreCommunityRequests(let inputId), .reviewCommunityRequest(let inputId, _, _), .reviewAllCommunityRequests(let inputId, _)"):
    assert before.count(part) == 2
    before = before.replace(part, "")
assert before == edits(current, rebased)
print("All edits in the 14 files match the tested patch after removing the community cases already removed upstream.")
