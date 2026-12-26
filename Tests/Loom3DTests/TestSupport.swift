import Loom3D
import XCTest

class Loom3DTestCase: XCTestCase {
    override func setUp() {
        super.setUp()
        Loom3D.install()
    }
}

class Headless3DTestCase: Loom3DTestCase {
    override func setUp() {
        super.setUp()
        Loom3D.headless = true
    }

    override func tearDown() {
        Loom3D.headless = false
        super.tearDown()
    }
}
