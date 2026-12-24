# Repeating the Windows media measurements

The scripts and measurements here live on the test branch only. The [source changes](https://github.com/Kapuletti27/Loom/compare/cc947ee444f7109db07153d394f7d21d23353214...4d8050c850a10559f6cf1a5edde3ec8b5e867016) are four Rust files.

## Run on Windows x64

Install a recent Python 3, Git, stable Rust MSVC and the Microsoft C++ build tools. The original runs used rustc 1.100.1. Start from an empty directory. The scripts need a full history through the source revisions, a writable output folder for each run and access to crates.io on a cold cache.

```powershell
git clone --branch experiment/media-video-tests https://github.com/Kapuletti27/Loom.git loom-media
Set-Location loom-media
python -B tools/media-review.py gif ../gif-results
python -B tools/media-review.py nv12 ../nv12-results
```

Pass `--verify-only` to either command to skip timing. Use fresh output directories. For reproducible CPU timings keep the system idle, use the same power settings, and fix process affinity to one suitable core. The scripts read both revisions with `git show` and leave the checkout alone.

## How to read the numbers

The base is `cc947ee444f7109db07153d394f7d21d23353214`, the candidate is `4d8050c850a10559f6cf1a5edde3ec8b5e867016`. The timed code was originally taken from f556d961 for NV12 and c98afed0 for GIF. The four input files have identical Git blob IDs at the common base. The later lib.rs split out the opaque image decoder. The isolated GIF harness generated from both versions of lib.rs matches byte for byte.

| Workload | First median in ms | Repeat median in ms | First p95 in ms | Repeat p95 in ms |
|---|---:|---:|---:|---:|
| WinRT sample, 1080p | 6.029 → 4.429 | 6.039 → 4.463 | 7.851 → 4.959 | 6.455 → 5.081 |
| WinRT sample, 4K | 22.505 → 16.006 | 23.586 → 16.356 | 26.883 → 16.805 | 28.286 → 21.929 |
| GIF screen updates | 12.028 → 6.866 | 12.433 → 6.890 | 12.918 → 7.388 | 23.901 → 9.497 |
| GIF moving patch | 43.913 → 22.520 | 45.344 → 22.403 | 49.058 → 25.495 | 48.892 → 33.885 |
| GIF full updates | 39.459 → 38.546 | 35.859 → 36.422 | 61.437 → 42.661 | 40.719 → 40.795 |
| GIF repository sample | 0.052 → 0.053 | 0.054 → 0.055 | 0.053 → 0.055 | 0.057 → 0.058 |

Each observation is the average time per operation in one batch. Order alternates AB and BA. The median is over paired batches for each version. The p95 uses nearest rank. Each series is independent.

**NV12.** [A](nv12-series-a.csv) and [B](nv12-series-b.csv) have width, height, WinRT enabled, pair number, base ns, candidate ns. Each size and mode has two warm-up pairs followed by 32 measured pairs. False measures conversion, true also includes creating and releasing a WinRT MediaStreamSample. Input generation and total MP4 export are outside timing. Isolated conversion p95 was noisy on small inputs. The isolated harness uses Rust slices in place of FFI and omits the shell apartment helper. It tests the two planes and sample timestamps and writes H.264 to memory. File-based tests run in [Windows integration](https://github.com/Kapuletti27/Loom/actions/runs/51560452952).

**GIF.** [A](gif-series-a.json) and [B](gif-series-b.json) contain the raw observations, batch sizes and summaries for all 16 inputs. The timer includes opening and dropping the GIF from memory through the GIF-only wrapper. There is one warm-up per batch and 24 paired batches per input. [Verification](verification.json) covers 1,829 frames, 504,475,632 RGBA bytes, timestamps and packed commands. The 64×48 sample costs an extra 1–2 microseconds. Full updates and opaque noise use the fallback and some tail timings increased. The [full media suite](https://github.com/Kapuletti27/Loom/actions/runs/51560124359) also runs the MP4 and WebM test omitted from the isolated harness.
