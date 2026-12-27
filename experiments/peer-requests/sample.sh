#!/usr/bin/env bash
set -euo pipefail
test "$GITHUB_REPOSITORY" = Kapuletti27/Loom
scripts="$PWD/experiments/peer-requests"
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
    if ! python3 -u -B packages/TelegramHost/build.py --engine "$engine" --jobs 4 --configuration debug > "$log" 2>&1; then
        python3 -B "$scripts/diagnose.py" "$log"
        return 1
    fi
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
        test "$rev" = "$CANDIDATE" || { test "$rev" = "$SOURCE" && test "$2" = "AppWiring"; }
        printf 'Test %s %s\n' "$2" "$rev"
        python3 -B "$scripts/packages.py" "$engine" "$RUNNER_TEMP" "$2"
        ;;
    *) exit 2 ;;
esac
