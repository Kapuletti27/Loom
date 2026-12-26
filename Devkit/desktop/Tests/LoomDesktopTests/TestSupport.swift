import CLoomHost
import Foundation
import LoomCompiler
import LoomGeometry
import XCTest
@testable import LoomCore
@testable import LoomDesktop
@testable import LoomNavigation
@testable import LoomRenderer
@testable import LoomUI

func find(_ screen: Screen, _ id: String) -> Element? {
    if screen.runtime.root.style.id == id { return screen.runtime.root }
    var found: Element?
    screen.runtime.root.forEachDescendant { if $0.style.id == id { found = $0 } }
    return found
}

func element(_ screen: Screen, _ id: String) throws -> Element {
    var found: Element?
    screen.runtime.root.forEachDescendant { if $0.style.id == id { found = $0 } }
    return try XCTUnwrap(found)
}

struct Drawn: Equatable {
    let name: String
    let alpha: Double
    let rect: CGRect
}

func rightClick(_ screen: Screen, _ p: CGPoint) {
    screen.down(p, button: 1, clicks: 1, modifiers: 0)
    screen.up(p, button: 1, clicks: 1, modifiers: 0)
}

func node(_ screen: Screen, _ label: String) throws -> Access.Node {
    try XCTUnwrap(screen.accessNodes().first { $0.label == label })
}

func slot(_ index: Int) -> CGRect { CGRect(x: 4 + 98 * index, y: 4, width: 98, height: 40) }

class DesktopTextTestCase: XCTestCase {
    override class func setUp() {
        super.setUp()
        prepareDesktopText()
    }
}

class DesktopStageTestCase: XCTestCase {
    override func setUp() {
        super.setUp()
        DesktopStage.install()
    }
}

class DesktopStageTextTestCase: DesktopStageTestCase {
    override class func setUp() {
        super.setUp()
        prepareDesktopText()
    }
}
