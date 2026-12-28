import AppKit
import Foundation

NSApplication.shared.setActivationPolicy(.prohibited)
guard CGMainDisplayID() != kCGNullDirectDisplay, NSScreen.main != nil else { exit(20) }
// This window never becomes visible. No window enumeration or screen capture.
let window = NSWindow(contentRect: NSRect(x: -12000, y: -12000, width: 32, height: 32),
                      styleMask: [.borderless], backing: .buffered, defer: false)
window.isReleasedWhenClosed = false
guard window.windowNumber > 0 else { exit(21) }
window.close()
guard LoomBenchCounters.footprintKB() > 0 else { exit(22) }
let before = LoomBenchCounters.process()?.instructions ?? 0
var result: UInt64 = 0
for i in 1...100_000 { result &+= UInt64(i) }
let after = LoomBenchCounters.process()?.instructions ?? 0
guard result == 5_000_050_000 else { exit(23) }
print(before > 0 && after > before ? "retired" : "unavailable")
