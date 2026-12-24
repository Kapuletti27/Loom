# Repeating the RGBA measurements

The [candidate](https://github.com/Kapuletti27/Loom/compare/29281507da76a0830c19baf67311002ab4de9eb9...d4e10c35c7578bfc106bffb060c5e72a9098792f) changes only Devkit/media/src/lib.rs. The two source files read by the harness match cc947ee4 and the PR base 29281507. Run on Windows x64 with Python 3, Git, the Microsoft C++ build tools and Rust MSVC. Measurements used rustc 1.100.1 in Release.

```powershell
git clone --branch experiment/media-video-tests https://github.com/Kapuletti27/Loom.git loom-media
Set-Location loom-media
python -B tools/alpha-review.py
python -B tools/alpha-review.py ../alpha-check --verify-only
python -B tools/alpha-review.py ../alpha-results
```

The first command after checkout summarizes the archived CSVs. The second checks both versions. The third runs a new comparison. Use new output directories. The script reads the two source revisions from the clone with git show, checks the Git blob IDs and extracts the still-image path without the FFI, video and animation dispatch. The crate uses image 0.25.10. Seven synthetic RGBA images in both PNG and lossless WebP are decoded from memory and compared with the reference pixel conversion. The raw timings exclude the preparatory copy. The file-format timings include decoding, orientation, RGBA conversion and dropping the image. Generation and disk I/O are outside timing.

## Method

Each of the eight series alternates base and candidate order. There are two warm-ups and 24 measured pairs for each input and path. Series B, C, F and H reverse scenario order and start with the candidate. Each observation is the time per operation in one batch. The table pools 192 pairs per row. The p95 uses nearest rank. Keep the machine idle and use the same core affinity for repeated runs.

| 1024×1024 RGBA | Median in ms | Time saved | p95 in ms | Faster pairs |
|---|---:|---:|---:|---:|
| Gradient, conversion | 1.914 → 0.771 | 59.71% | 2.689 → 1.125 | 191/192 |
| Gradient PNG | 9.847 → 8.717 | 11.48% | 21.378 → 20.211 | 166/192 |
| Gradient WebP | 14.212 → 13.017 | 8.41% | 20.171 → 19.794 | 178/192 |
| Cutout PNG | 6.973 → 6.300 | 9.65% | 11.421 → 9.045 | 176/192 |
| Cutout WebP | 9.328 → 8.581 | 8.01% | 11.145 → 10.448 | 176/192 |
| Opaque PNG | 6.160 → 6.178 | −0.30% | 7.505 → 7.747 | 94/192 |

Tail timings fluctuated. On gradient PNG, p95 for A–D rose from 13.294 to 20.216 ms, while E–H fell from 24.891 to 18.415 ms. The opaque shortcut is unchanged. The pooled opaque WebP median was 0.22% lower. These are isolated still-image measurements. Video playback speed and an Arena round are outside their scope.

[Full media tests and C ABI checks](https://github.com/Kapuletti27/Loom/actions/runs/51561940099) passed on Windows and Linux. The six local checks include all component and alpha pairs, hidden colors, incomplete blocks and slice offsets.
