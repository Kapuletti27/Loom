#!/usr/bin/env bash
set -euo pipefail
case "$1" in
  baseline) version=$BASE; expected=unchanged ;;
  candidate) version=$CANDIDATE; expected=copied ;;
  *) exit 2 ;;
esac
test "$GITHUB_REPOSITORY" = Kapuletti27/Loom
test "$(git -C client rev-parse HEAD)" = "$SOURCE"
test "$(git -C client ls-tree HEAD packages/Loom | awk '{print $3}')" = "$GITLINK"
test "$(git -C client/submodules/telegram-ios rev-parse HEAD)" = "$IOS"
scripts="$PWD/experiments/hosted-text-drag-sample"
loom=client/packages/Loom
observations="$RUNNER_TEMP/selection-$GITHUB_RUN_ATTEMPT"
out="$observations/$1"
test ! -e "$out"
git -C "$loom" diff --quiet -- Sources Devkit/desktop/Sources
git -C "$loom" checkout --quiet --detach "$version"
test "$(git -C "$loom" rev-parse HEAD)" = "$version"
build_client() {
  local log="$RUNNER_TEMP/telegram-$version-$1.log"
  if ! (cd client && python3 -u -B packages/TelegramHost/build.py --engine "$RUNNER_TEMP/telegram-engine" --jobs 4 --configuration debug) > "$log" 2>&1; then
    echo "Build failed during $1"
    grep -Eo 'error:|fatal|no space left|not installed|not found' "$log" | sort | uniq -c || true
    python3 - "$log" <<'PY'
import re
import sys
from pathlib import Path
diagnostics = set()
with Path(sys.argv[1]).open(errors="replace") as lines:
    for line in lines:
        match = re.search(r"/(StartPages|main|PortableNativeControls|EditorAccess|DesktopStage|PortableLoomView|Screen|TextDrag|FileDrops|PortableTextEditor)\.swift:([0-9]{1,6}):([0-9]{1,6}): error:", line)
        if match:
            kind = next((key for key in ("cannot find", "cannot convert", "has no member", "is inaccessible", "ambiguous", "missing argument", "extra argument", "does not conform") if key in line), "other")
            diagnostics.add((*match.groups(), kind))
for report in sorted(diagnostics)[:15]:
    print("compiler location", *report)
PY
    rm -f "$log"
    df -h .
    return 1
  fi
  app=$(tail -1 "$log")
  rm -f "$log"
  test "$(basename "$app")" = Telegram
  test -x "$app"
  git -C "$loom" diff --quiet -- Sources/LoomUI/Renderer/DesktopStage.swift Sources/LoomUI/Renderer/Screen.swift
}
isolated_display() {
  xvfb-run -a -s '-screen 0 1600x1000x24' bash -euc '
    openbox >/dev/null 2>&1 & wm=$!
    trap "kill $wm 2>/dev/null || true" EXIT
    "$@"
  ' -- "$@"
}
probe=(python3 -B "$scripts/prepare_share_drag.py")
pins=(--loom "$version" --gitlink "$GITLINK")
"${probe[@]}" check client "${pins[@]}"
build_client plain
git -C "$loom" diff --quiet -- Sources
git -C client diff --quiet -- packages/TelegramHost/Sources
plain_hash=$(sha256sum "$app" | cut -d' ' -f1)
idle=0
isolated_display python3 -u -B "$scripts/measure_idle.py" "$app" "$out" --loom "$version" || idle=$?
mkdir -p "$out"
printf 'client=%s\nloom=%s\noriginal_gitlink=%s\nios_mirror=%s\nplain_sha256=%s\nidle_exit=%s\n' "$SOURCE" "$version" "$GITLINK" "$IOS" "$plain_hash" "$idle" > "$out/versions.txt"
swift --version >> "$out/versions.txt"
"${probe[@]}" prepare client "${pins[@]}"
restore_probes() { "${probe[@]}" restore client "${pins[@]}"; }
trap restore_probes EXIT
build_client gesture
debug_hash=$(sha256sum "$app" | cut -d' ' -f1)
test "$debug_hash" != "$plain_hash"
printf 'probe_sha256=%s\n' "$debug_hash" >> "$out/versions.txt"
forward=0
reverse=0
isolated_display "${probe[@]}" run client "$app" "${pins[@]}" --expect "$expected" || forward=$?
isolated_display "${probe[@]}" run client "$app" "${pins[@]}" --expect "$expected" --reverse || reverse=$?
printf 'forward_exit=%s\nreverse_exit=%s\n' "$forward" "$reverse" >> "$out/versions.txt"
trap - EXIT
restore_probes
git -C client diff --quiet -- packages/TelegramHost/Sources
git -C "$loom" diff --quiet -- Sources
if [[ $1 == baseline ]]; then
  # A failed reproduction cannot qualify a fix. Collect the reverse report first.
  test "$forward" -eq 0
  test "$reverse" -eq 0
else
  python3 -B "$scripts/measure_idle.py" --compare "$observations/baseline" "$observations/candidate"
  test "$forward" -eq 0
  test "$reverse" -eq 0
fi
