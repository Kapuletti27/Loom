# Loom #541 · desktop path cache

24 December 2026 · Personal fork, exploratory measurements only. No round claimed.

[Source diff](https://github.com/Kapuletti27/Loom/compare/14a8058f32553d16a95929cb90b4d496f57cd159...b1a7dc748db8206ccdc83d757640f1db05402f5a) · [Arena rules](https://github.com/TelegramMessenger/Loom/blob/14a8058f32553d16a95929cb90b4d496f57cd159/tools/arena/README.md) · [Per-track numbers and test differences](results-541.json)

The starting Stroke.swift matches the file merged in [Loom PR #2709](https://github.com/TelegramMessenger/Loom/pull/2709), including its existing measurement cache. This experiment measures only the incremental change. The patch caches the first drawable node and its bounds alongside each compiled SVG path. Animated masks use the current frame bounds. Stroke outlines reuse a trim end only for the same edge and distance. The source branch changes four Swift implementation files and two test files. The harness stays in this branch.

## Measurements

Each comparison uses the unmodified desktop Arena judge with five runs per batch in ABBA order. Both sides use the same source revision plus the six-file change on the candidate side. The two scenarios cover the target and a control. The percentage column is positive when a lower median favors the patch. Noise is the larger of the two reported values. The frame time p95 and the process-time median measure different quantities.

### [windows](https://github.com/Kapuletti27/Loom/actions/runs/51537915912/job/159279686597)

The 520×1360 and 460×1360 client areas extended below the 1600×1200 virtual display. Both builds rendered all eight probe frames in each scenario. The full Arena command used the published scene dimensions and frame counts.

| Scenario | Metric | Base | Patch | Reduction | Noise | p95 base | p95 patch | Arena |
|---|---|---:|---:|---:|---:|---:|---:|---|
| chatlist-animated-rows | time (ms) | 14.4206 | 13.6068 | 5.64% | 14.63% | 3.6973 | 3.4972 | same |
| chatlist-animated-rows | memory (MB) | 139.8 | 139.5 | 0.21% | 0.79% | 140.1 | 140.4 | same |
| chatlist-animated-rows | cycles (M) | 7686.345 | 7589.62 | 1.26% | 1.31% | 7740.8 | 8021.71 | same |
| chatlist-animated-rows | settled-memory (MB) | 141.05 | 140.3 | 0.53% | 0.80% | 141.3 | 141.1 | same |
| stories-collapse | time (ms) | 9.1797 | 8.1706 | 10.99% | 30.79% | 1.8276 | 1.8185 | same |
| stories-collapse | memory (MB) | 75.7 | 76.55 | -1.12% | 2.28% | 77.1 | 77.3 | same |
| stories-collapse | cycles (M) | 4622.15 | 4588.275 | 0.73% | 0.74% | 4672.14 | 4662.01 | same |
| stories-collapse | settled-memory (MB) | 72.9 | 72.9 | 0.00% | 0.85% | 73.6 | 73.2 | same |

### [linux-x11](https://github.com/Kapuletti27/Loom/actions/runs/51537237966/job/159277444621)

Xvfb at 1920×1600. The upstream release and the native candidate were packaged on separate Ubuntu 24.04 workers and timed on one X11 worker. Both scenarios completed without failed samples. No X11 track won or regressed.

| Scenario | Metric | Base | Patch | Reduction | Noise | p95 base | p95 patch | Arena |
|---|---|---:|---:|---:|---:|---:|---:|---|
| chatlist-animated-rows | time (ms) | 3.2092 | 3.1936 | 0.49% | 24.40% | 1.9383 | 1.9668 | same |
| chatlist-animated-rows | memory (MB) | 123.8 | 123.7 | 0.08% | 0.20% | 124 | 123.8 | same |
| chatlist-animated-rows | settled-memory (MB) | 125.15 | 125.1 | 0.04% | 0.20% | 125.4 | 125.2 | same |
| stories-collapse | time (ms) | 2.1193 | 2.1689 | -2.34% | 21.64% | 1.351 | 1.3627 | same |
| stories-collapse | memory (MB) | 63.5 | 63.6 | -0.16% | 0.79% | 64 | 63.9 | same |
| stories-collapse | settled-memory (MB) | 63.55 | 63.6 | -0.08% | 0.78% | 64 | 63.9 | same |

Arena marked all 14 rows across both platforms as same. The complete Windows comparison did not clear the 3% threshold for cycles. The time reduction was smaller than run-to-run variation. The judge reported no Windows regressions or failed gates. The earlier Windows attempts with incomplete windows are excluded.

## Checks and limitations

- [Patch preflight](https://github.com/Kapuletti27/Loom/actions/runs/51521418229/job/159225892623) verified file identities, clean reverse application, safety checks and 41 Arena tests. The [Release packages](https://github.com/Kapuletti27/Loom/actions/runs/51522027639/job/159227981819) were built together and rechecked by SHA-256 before the complete Windows comparison.
- [Windows XCTest](https://github.com/Kapuletti27/Loom/actions/runs/51521418229/job/159226012286) passed all 33 original and 36 patched cases in the four focused suites. In the full suite, 2,204 passed, 66 failed and 11 were skipped before the patch. Afterward 2,206 passed, 67 failed and 11 were skipped. All three new cases passed. The extra failure is LineHeightTests.testTheSystemLineGridKeepsTheInkOfEachSizeAtBothScales at 2×. It did not recur in the [independent repetitions](https://github.com/Kapuletti27/Loom/actions/runs/51540916125). The exact assertion passed 10/10 times in isolation on each revision, then passed in both full suites. The two repeated suites had exactly the same 66 failing test names and 11 skips per side, with 2,204 passing on the original and 2,207 passing on the patch. The first mismatch remains recorded. Its cause was not established.
- [Isolated text renders](https://github.com/Kapuletti27/Loom/actions/runs/51537237966/job/159277444664) used 16 font sizes and six repetitions per binary per input. At 2× each input had one identical output across both builds. At 1× the normal text scene produced the same two variants on both sides. This diagnostic does not rerun the original in-process assertion.
- [Windows pixel controls](https://github.com/Kapuletti27/Loom/actions/runs/51533267962/job/159264513646) matched in all eight groups of four images. The wait arguments produced the original image on Windows, so the test does not establish that different animation phases match. [Linux controls](https://github.com/Kapuletti27/Loom/actions/runs/51533267962/job/159264513669) matched for fixed Day and Night scenes. Animated shots varied even on repeated runs of the same binary. Exact animated parity on Linux is unverified.
- [Eight fixed rotations and stroke starts](https://github.com/Kapuletti27/Loom/actions/runs/51542552370) were rendered in two themes with two captures per build and case. All 16 gradient-mask cases on Linux were distinct and matched between builds. On Windows only two distinct images appeared, one per theme, on both builds. That control failed. [Direct strokes without a mask](https://github.com/Kapuletti27/Loom/actions/runs/51542971304) produced 16 distinct and matching images on each platform. These are separate diagnostics using explicit positions.
- File drops and text selection passed on both builds on both platforms. Five IME undo-depth checks failed with identical logs before and after on each platform. The [native matrix](https://github.com/Kapuletti27/Loom/actions/runs/51523658752) also reported Swift type-checking failures in Loom3D, reproduced on [unmodified upstream](https://github.com/Kapuletti27/Loom/actions/runs/51533267962/job/159264513626). Three native macOS jobs were cancelled. Rust GPUI and media jobs passed on Windows and Linux, as did portable Swift on Linux.
- The original Windows portable run stopped in the clock-change test. With the same patch on [9ff2d429](https://github.com/Kapuletti27/Loom/actions/runs/51529421073/job/159252073251), that case passed. Of 7,580 tests, 7,576 passed, three skipped and one failed in ScreenResolverTests with a temporary-directory permission error. This was a separate compatibility check.
- A [separate 1,440-frame CPU profile](https://github.com/Kapuletti27/Loom/actions/runs/51538943057/job/159282988805) on the original Linux release contained only 98 samples. It does not establish that trim calculation is a major contributor. The profiling run is excluded from Arena totals.

- The patch applied cleanly to the relevant files from 9ff2d429, ba368175 and 179baa55. These checks on source snapshots do not imply fresh full builds.

## Reproduction

Check out TelegramMessenger/Loom at `14a8058f32553d16a95929cb90b4d496f57cd159`. Make two clean worktrees from that revision and apply [desktop-paths.patch](desktop-paths.patch) to the second. Commit locally so the reports identify different revisions. Run `./package.sh` inside `Devkit/desktop` on each side. Use a display tall enough to fit the full 1,360-pixel client. From the patched repository run the following command with your two checkout paths.

```sh
python3 -B tools/arena/arena duel --backend desktop --base ../base --head . --runs 5 --keep ../reports --json ../verdict.json chatlist-animated-rows stories-collapse
```

Only a maintainer can adjudicate a provisional round. The runner artifacts expire. This report records the extracted measurements and the limitations of this experiment.
