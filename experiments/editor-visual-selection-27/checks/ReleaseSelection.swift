
#if LOOM_PORTABLE
import Dispatch
extension PortableTextEditorTests {
    func testTimedSelectionCollapse() {
        let after = ProcessInfo.processInfo.environment["EDGE_BUILD"] == "after"
        let selected = NSRange(location: 3, length: 2)
        for (name, text, left) in [("hebrew","A אבגד B",after ? 5 : 3), ("english","א abcd ב",after ? 3 : 5), ("control","A abcd B",3)] {
            editor.setAttributedText(NSAttributedString(string: text, attributes: editor.typingAttributes))
            for (k, pos) in [("left",left), ("right",8-left)] {
                editor.select(selected)
                XCTAssertTrue(key(k, expecting: .selection(NSRange(location: pos, length: 0))))
            }
            func batch() -> Double {
                let start = DispatchTime.now().uptimeNanoseconds
                for n in 0..<1000 {
                    editor.select(selected)
                    _ = key(n.isMultiple(of: 2) ? "left" : "right")
                }
                return Double(DispatchTime.now().uptimeNanoseconds - start) / 1_000_000
            }
            _ = batch()
            let samples = (0..<11).map { _ in batch() }
            print("EDGE_RELEASE after=\(after) case=\(name) median_us=\(samples.sorted()[5]) values=\(samples)")
            XCTAssertEqual(editor.selection, NSRange(location: 8-left, length: 0))
        }
    }
}
#endif
