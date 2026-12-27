"""Validate the probe result emitted by a full Linux TelegramHost sample run."""
import argparse
import json
import re
from pathlib import Path

MARK = "segment-3437-result "
PAGE = "storage.usage"
FIELDS = {
    "before", "after", "same_element", "reused_key", "initial_tab",
    "after_stale", "after_fresh",
}
BAD = re.compile(r"page-refused|segment-3437-error|page-crash", re.IGNORECASE)


def verify(log, variant):
    if variant not in ("base", "fixed"):
        raise ValueError("unknown variant")
    result = None
    phase = 0
    for line in log.splitlines():
        if BAD.search(line):
            raise ValueError("sample refused, crashed or returned a probe error")
        if line.endswith("page-opens " + PAGE) and phase == 0:
            phase = 1
        elif MARK in line and phase == 1:
            result = json.loads(line.split(MARK, 1)[1])
            phase = 2
        elif line.endswith("page-closed " + PAGE) and phase == 2:
            phase = 3
        elif line.endswith("page-end") and phase == 3:
            phase = 4
        elif MARK in line or re.search(r"page-(opens|closed|end)(?:\s|$)", line):
            raise ValueError("unexpected or duplicate event")
    if phase != 4 or not isinstance(result, dict) or set(result) != FIELDS:
        raise ValueError("incomplete sample run")
    if result["before"] != ["peers", "media", "files"] or result["after"] != ["peers", "files"]:
        raise ValueError("unexpected tab lists")
    if result["same_element"] is not True or result["initial_tab"] != "peers":
        raise ValueError("comparison requires the same mounted strip with Chats selected")
    wants_reuse = variant == "base"
    if result["reused_key"] is not wants_reuse:
        raise ValueError("unexpected accessibility key")
    if result["after_stale"] != ("files" if wants_reuse else "peers"):
        raise ValueError("unexpected result of retained press")
    if result["after_fresh"] != ("peers" if wants_reuse else "files"):
        raise ValueError("fresh action did not change selection")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=("base", "fixed"))
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.log.read_text(encoding="utf-8", errors="replace"), args.variant)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Sample probe rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))
