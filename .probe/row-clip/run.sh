#!/bin/bash
set -euo pipefail
umask 077
[[ $# == 2 && $(uname -s) == Darwin && $(uname -m) == arm64 && $(sw_vers -productVersion) == 15.* ]]
[[ "$DEVELOPER_DIR" == /Applications/Xcode_26.2.app/Contents/Developer ]]
unset LOOM_PORTABLE LOOM_ANDROID LOOM_ANDROID_HOST LOOM_BENCH LOOM_OPTIMIZED_DEBUG LOOM_HOST_CAPTURE
unset SWIFTPM_TESTS_SKIP _SWIFTPM_SKIP_TESTS_LIST
export LC_ALL=en_US.UTF-8
here=$(cd "$(dirname "$0")" && pwd -P)
mkdir "$2"
out=$(cd "$2" && pwd -P)
cd "$1"
xcode=$(xcodebuild -version | awk 'NR == 1 {print $2}')
swift=$(swift --version | sed -nE 's/.*Swift version ([0-9.]+).*/\1/p')
[[ $xcode == 26.2 && $swift =~ ^6[.]2([.][0-9]+)?$ ]]
platform=$(xcrun --sdk macosx --show-sdk-platform-path)
xctest="$platform/Developer/Library/Frameworks/XCTest.framework/XCTest"
minos=$(xcrun vtool -show-build "$xctest" | python3 -I -B -c '
import re, sys
versions = re.findall(r"^\s*platform\s+MACOS\s*\n\s*minos\s+(\d{1,2}\.\d{1,2}(?:\.\d{1,2})?)\s*$", sys.stdin.read(), re.M)
if not versions:
    sys.exit(1)
print(max("12.0", *versions, key=lambda v: tuple(map(int, v.split(".")))))
')
target="arm64-apple-macosx$minos"
printf 'ROWS Xcode %s Swift %s deployment %s\n' "$xcode" "$swift" "$target" | tee "$out/toolchain.txt"
swift -e 'import AppKit
let app = NSApplication.shared
guard !NSScreen.screens.isEmpty else { exit(2) }
let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 40, height: 40), styleMask: .borderless, backing: .buffered, defer: false)
window.orderFront(nil)
guard window.windowNumber > 0 else { exit(3) }' >/dev/null 2>&1
python3 -I -B "$here/check.py" "$out" "$target"
