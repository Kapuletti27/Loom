#!/usr/bin/env bash
set -euo pipefail
test "$GITHUB_REPOSITORY" = Kapuletti27/Loom
scripts="$PWD/experiments/chat-music-host"
fixture="$scripts/prepare_sample.py"
engine="$RUNNER_TEMP/telegram-engine"
cd client
rev=$(git rev-parse HEAD)
test "$rev" = "$SOURCE" || test "$rev" = "$CANDIDATE"
test "$(git rev-parse HEAD:packages/Loom)" = "$GITLINK"
test "$(git -C packages/Loom rev-parse HEAD)" = "$GITLINK"
test "$(git -C submodules/telegram-ios rev-parse HEAD)" = "$IOS"
test -z "$(git diff --name-only --ignore-submodules=all)"
build() {
    local log="$RUNNER_TEMP/$1-$rev.log"
    local jobs=4
    for try in 1 2; do
        if python3 -u -B packages/TelegramHost/build.py --engine "$engine" --jobs "$jobs" --configuration debug > "$log" 2>&1; then
            break
        fi
        df -h .
        free -h
        python3 -B "$scripts/diagnose.py" "$log"
        if [ "$try" = 2 ] || ! grep -Eiq 'signal 9|out of memory|[Kk]illed|connection reset|HTTP [45]0[23849]|timed out|connection timeout|temporary failure' "$log"; then
            return 1
        fi
        echo 'Recover an interrupted build from its existing products with one worker'
        jobs=1
    done
    test -x packages/TelegramHost/.build/debug/Telegram
    printf '%s %s\n' "$1" "$rev"
    df -h .
}
case "$1" in
    plain)
        build unmodified-host
        ;;
    exercise)
        python3 -B "$fixture" prepare "$PWD" --revision "$rev"
        trap 'python3 -B "$fixture" restore "$PWD" --revision "$rev"' EXIT
        build offline-probe
        xvfb-run --auto-servernum --server-args="-screen 0 1440x960x24 -nolisten tcp" \
            python3 -B "$fixture" run "$PWD" --revision "$rev"
        ;;
    tests)
        test "$rev" = "$CANDIDATE"
        printf 'Test %s %s\n' "$2" "$rev"
        python3 -B "$scripts/packages.py" "$engine" "$RUNNER_TEMP" "$2"
        ;;
    *) exit 2 ;;
esac
