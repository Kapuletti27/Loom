"""Describe five paired, offline Telegram runs on one runner. No score estimation."""
import json
import math
import statistics as stats
import sys
from pathlib import Path


def compare(root):
    rows = {}
    for n in range(1, 6):
        for phase in ("before", "after"):
            label = f"{phase}-{n}"
            run = json.loads((root / label / "result.json").read_bytes())
            if run.get("phase") != label or run.get("ok") is not True:
                raise ValueError(f"Missing or invalid measurement for {label}")
            rows[phase, n] = run
    if len({r["library"] for r in rows.values()}) != 1:
        raise ValueError("Loader path changed during comparison")
    result = {}
    for scenario in ("idle_chat", "idle_minimized", "typing"):
        report = result[scenario] = {}
        for metric in ("cpu_percent_one_core", "rss_peak_kib"):
            pairs = []
            for n in range(1, 6):
                pair = []
                for phase in ("before", "after"):
                    sample = rows[phase, n][scenario]
                    duration, value = sample["elapsed_s"], sample[metric]
                    if not math.isfinite(duration) or duration < (9.9 if scenario == "typing" else 59.9):
                        raise ValueError(f"Short sample for {phase}-{n} {scenario}")
                    if not math.isfinite(value) or value < 0:
                        raise ValueError(f"Bad {metric} for {phase}-{n} {scenario}")
                    pair.append(value)
                pairs.append(pair)
            changes = [b - a for a, b in pairs]
            before, after = map(stats.median, zip(*pairs))
            report[metric] = dict(
                pairs=pairs, before=before, after=after, median_paired_delta=round(stats.median(changes), 4),
                pairs_lower=sum(d < 0 for d in changes), pairs_higher=sum(d > 0 for d in changes),
            )
    return result


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    output = json.dumps(compare(folder), indent=2, allow_nan=False)
    (folder / "summary.json").write_text(output + "\n", encoding="utf-8")
    print(output)
