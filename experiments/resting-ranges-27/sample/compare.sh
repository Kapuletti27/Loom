#!/usr/bin/env bash
set -euo pipefail
lab="$GITHUB_WORKSPACE/experiments/resting-ranges-27/sample"
out="$GITHUB_WORKSPACE/evidence"
engine="$RUNNER_TEMP/telegram-engine"
window="$PWD/packages/Loom/Devkit/gpui"
manifest="$PWD/rust/window/Cargo.toml"
built="$window/target/release/libloom_gpui.so"
paths=(Devkit/gpui/src/desktop/stage/{cycle,damage}.rs)
select_sources() {
  for path in "${paths[@]}"; do
    git -C ../host show "$1:$path" > "$RUNNER_TEMP/next.rs"
    cp "$RUNNER_TEMP/next.rs" "packages/Loom/$path"
    git -C ../host show "$1:$path" | cmp - "packages/Loom/$path"
  done
  git -C packages/Loom diff --check
  git -C packages/Loom diff --stat -- Devkit/gpui/src
}
select_sources "$BASE"
log="$RUNNER_TEMP/build-before.log"
if ! python3 -u -B packages/TelegramHost/build.py --engine "$engine" --jobs 4 > "$log" 2>&1; then
  grep -Ei 'error:|fatal|no space left|missing:|not installed|not found' "$log" | head -20 || true
  tail -25 "$log"
  df -h .
  exit 1
fi
tail -4 "$log"
app=$(realpath "$(tail -1 "$log")")
test -x "$app"
test "$(basename "$app")" = Telegram
test -s "$built"
mkdir -p "$RUNNER_TEMP"/{before,after}
cp "$built" "$RUNNER_TEMP/before/"
select_sources "$SOURCE"
(
  cd "$window"
  cargo rustc --locked --release --lib --jobs 4 --manifest-path "$manifest" --target-dir "$window/target"
)
cp "$built" "$RUNNER_TEMP/after/"
if cmp -s "$RUNNER_TEMP/"{before,after}/libloom_gpui.so; then
  echo "::error::No difference between the two compiled libraries"
  exit 1
fi
sha256sum "$app" "$RUNNER_TEMP/"{before,after}/libloom_gpui.so | tee "$out/binaries.txt"
df -h .
for round in 1 2 3 4 5; do
  order=(before after)
  if (( round % 2 == 0 )); then order=(after before); fi
  for phase in "${order[@]}"; do
    label="$phase-$round"
    fixture="$RUNNER_TEMP/empty-$label"
    mkdir "$fixture"
    so="$RUNNER_TEMP/$phase/libloom_gpui.so"
    # Keep the same path in the ELF loader for both versions.
    cp "$so" "$built"
    cmp "$so" "$built"
    echo "$label $(sha256sum "$built")"
    if (( round == 1 )); then
      mkdir "$fixture-damage"
      timeout -k 10s 330s python3 -u -B "$lab/check_idle.py" "$app" "$fixture-damage" "$built" "$out" "$phase-damage" --damage
    fi
    timeout -k 10s 330s python3 -u -B "$lab/check_idle.py" "$app" "$fixture" "$built" "$out" "$label"
  done
done
python3 -B "$lab/summary.py" "$out"
