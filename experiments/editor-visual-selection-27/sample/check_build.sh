#!/usr/bin/env bash
set -euo pipefail
phase="$1"
mapfile -t paths < "$RUNNER_TEMP/patch-paths"
rev="$BASE"
if [[ "$phase" == after ]]; then rev="$SOURCE"; fi
git -C packages/Loom restore --source="$rev" --worktree -- "${paths[@]}"
git -C packages/Loom diff --exit-code "$rev" -- "${paths[@]}"
echo "Building $phase $rev with identical seed"
log="$RUNNER_TEMP/build-$phase.log"
if ! python3 -u -B packages/TelegramHost/build.py --engine "$RUNNER_TEMP/telegram-engine" --jobs 4 > "$log" 2>&1; then
  grep -Ei 'error:|fatal|no space left|missing:|not installed|not found' "$log" | head -15 || true
  tail -25 "$log"
  df -h .
  exit 1
fi
tail -4 "$log"
app=$(tail -1 "$log")
test "$(basename "$app")" = Telegram
test -f "$app"
test -x "$app"
df -h .
if [[ "$phase" == before ]]; then
  mock="$GITHUB_WORKSPACE/evidence/chat-drive.log"
  rc=0
  timeout -k 15s 900s bash -euo pipefail -c '
    devkit="$PWD/packages/Loom/Devkit"
    export LOOM_HOST_CAPTURE=1 LOOM_HOST_LIBRARY="$devkit/gpui/target/release"
    echo "Reusing capture library from $LOOM_HOST_LIBRARY"
    test -s "$LOOM_HOST_LIBRARY/libloom_gpui.so"
    desktop="$devkit/desktop"
    build=(swift build --package-path "$desktop" --scratch-path "$RUNNER_TEMP/chat-drive" -c debug)
    bin=$("${build[@]}" --show-bin-path)
    export LOOM_DESKTOP="$bin/LoomDesktop"
    if [[ ! -x "$LOOM_DESKTOP" ]]; then
      "${build[@]}" --product LoomDesktop --jobs 4 -Xswiftc -use-ld=lld -Xlinker -z -Xlinker nostart-stop-gc -Xlinker -lfreetype -Xlinker -lfontconfig
    fi
    test -x "$LOOM_DESKTOP"
    echo "tools/loom/loom drive chat.screen --json"
    timeout -k 5s 90s xvfb-run -a dbus-run-session -- tools/loom/loom drive chat.screen --json > "$GITHUB_WORKSPACE/evidence/chat-drive.json"
    test -s "$GITHUB_WORKSPACE/evidence/chat-drive.json"
  ' > "$mock" 2>&1 || rc=$?
  echo "chat.screen mock exit=$rc" | tee -a "$mock"
  if (( rc != 0 )); then
    tail -20 "$mock"
    echo "::warning::Mock unavailable; continuing the full-client input checks"
  fi
fi
timeout 330 python3 -u -B ../experiments/editor-visual-selection-27/sample/check_editor.py "$app" "$GITHUB_WORKSPACE/fixtures" "$GITHUB_WORKSPACE/evidence" "$phase"
