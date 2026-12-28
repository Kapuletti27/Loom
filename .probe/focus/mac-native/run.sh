#!/bin/bash
set -euo pipefail
umask 077
exec 3>&1
exec >/dev/null 2>&1
stage=arguments
log=''
finish() {
    local rc=$?
    if [[ -n $log ]]; then rm -f "$log"; fi
    if (( rc != 0 )); then printf 'FOCUS error %s\n' "$stage" >&3; fi
}
trap finish EXIT
[[ $# == 2 || $# == 3 ]]
mode=${3:-candidate}
[[ $mode == candidate || $mode == baseline-veto ]]
here=$(cd "$(dirname "$0")" && pwd -P)
repo=$(cd "$1" && pwd -P)
mkdir "$2"
out=$(cd "$2" && pwd -P)
cd "$repo"
stage=platform
[[ $(uname -s) == Darwin && $(sw_vers -productVersion) == 26.* ]]
unset LOOM_PORTABLE LOOM_ANDROID LOOM_ANDROID_HOST LOOM_BENCH LOOM_OPTIMIZED_DEBUG
unset SWIFTPM_TESTS_SKIP _SWIFTPM_SKIP_TESTS_LIST LOOM_HOST_CAPTURE
export LC_ALL=en_US.UTF-8
command -v python3
command -v git
command -v swift
audit() { python3 -I -B "$here/audit.py" "$@" >&3; }
stage=source
audit prepare "$mode" "$out/prepare.json"
stage=toolchain
xcrun --sdk macosx --show-sdk-path
xcode=$(xcodebuild -version | awk 'NR==1 {print $2}')
swift=$(swift --version 3>&- | sed -nE 's/.*Swift version ([0-9.]+).*/\1/p')
[[ $xcode == 26.2 && $swift =~ ^6[.]2([.][0-9]+)?$ ]]
printf 'Xcode %s Swift %s\n' "$xcode" "$swift" | tee "$out/toolchain.txt" >&3
stage=windowserver
swift -e 'import AppKit
let app = NSApplication.shared
guard !NSScreen.screens.isEmpty else { exit(2) }
let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 40, height: 40), styleMask: .borderless, backing: .buffered, defer: false)
window.orderFront(nil)
guard window.windowNumber > 0 else { exit(3) }' 3>&-
stage=deployment
[[ $(uname -m) == x86_64 ]]
platform=$(xcrun --sdk macosx --show-sdk-platform-path)
xctest="$platform/Developer/Library/Frameworks/XCTest.framework/XCTest"
minos=$(xcrun vtool -show-build "$xctest" | python3 -I -B -c '
import re, sys
data = sys.stdin.read()
match = re.findall(r"^\s*platform\s+MACOS\s*\n\s*minos\s+(\d{1,2}\.\d{1,2}(?:\.\d{1,2})?)\s*$", data, re.M)
if not match:
    sys.exit(1)
print(max("12.0", *match, key=lambda value: tuple(map(int, value.split(".")))))
')
target="x86_64-apple-macosx$minos"
printf 'FOCUS deployment %s\n' "$target" >&3
stage=discovery
flags=(-Xswiftc -target -Xswiftc "$target" -Xswiftc -Xfrontend -Xswiftc -disable-round-trip-debug-types)
log=$(mktemp -t loom-focus)
printf 'FOCUS build discovery\n' >&3
rc=0
swift test list -v --disable-swift-testing "${flags[@]}" >"$log" 2>&1 3>&- || rc=$?
python3 -I -B -c '
import re, sys
count = 0
with open(sys.argv[1], errors="replace") as stream:
    for line in stream:
        if "swift-frontend" in line and " -module-name LoomUI " in line:
            args = re.findall(r"(?:^|\s)-target\s+([^\s]+)", line)
            if args and args[-1] in (sys.argv[2], sys.argv[2] + ".0"):
                count += 1
print("FOCUS observed LoomUI frontend invocations", count)
' "$log" "$target" >&3
audit discover "$mode" "$out/discover.json" "$log" "$rc"
groups=(veto)
if [[ $mode == candidate ]]; then groups=(core detached window virtual veto); fi
failed=0
for group in "${groups[@]}"; do
    stage=$group
    filter=$(python3 -I -B "$here/audit.py" filter "$group" -)
    [[ -n $filter ]]
    rc=0
    swift test --skip-build --disable-swift-testing "${flags[@]}" --filter "$filter" >"$log" 2>&1 3>&- || rc=$?
    audit cases "$group" "$out/$group.json" "$log" "$rc" || failed=1
done
stage=source-after
audit verify "$mode" "$out/verify.json"
stage=tests
(( failed == 0 ))
printf 'FOCUS complete %s\n' "$mode" >&3
