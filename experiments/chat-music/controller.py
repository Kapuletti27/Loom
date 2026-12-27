from pathlib import Path
import sys
controller = Path(sys.argv[1]).read_text()
out = Path(sys.argv[2])
template = Path(__file__).with_name("controller.swift.inc").read_text()

for label, start, end in [
    ("DECLARATION","    private var pending:", "    private var model:"),
    ("SELECT","    private func select(_ matches:", "    @discardableResult public func set(trackProgress:"),
    ("SUBSCRIBE","    public func playFromPlaylist(", "        switch effect {\n        case .subscribe:")]:
    assert controller.count(start) == controller.count(end) == template.count("// " + label) == 1
    block = controller[controller.index(start):controller.index(end)]
    assert len(block) > 25
    template = template.replace("// " + label,block)

assert "pending?.end = source" in template and "pending.load === subscription" in template
with out.open("a") as fp:
    fp.write("\n" + template)
