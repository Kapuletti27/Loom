import argparse
import json
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
import sweep


class SweepTests(unittest.TestCase):
    def test_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for name in ("first.loom", "second.loom", "first.mock.loom", "first.test.loom"):
                (root / name).touch()
            args = argparse.Namespace(list=None, changed=None)
            self.assertEqual([n for n, _ in sweep.documents(root, None, args)], ["first.loom", "second.loom"])
            args.list = "second.loom"
            self.assertEqual(sweep.documents(root, None, args), [("second.loom", root / "second.loom")])
            args.list = "../outside.loom"
            with self.assertRaises(ValueError):
                sweep.documents(root, None, args)

    def test_loading_and_error(self):
        mock = {"state": {"nested": {"loading": False, "error": ""}}}
        loading = sweep.setup_for("loading", mock, [])[0]
        self.assertTrue(loading["state"]["nested"]["loading"])
        self.assertFalse(mock["state"]["nested"]["loading"])
        self.assertEqual(sweep.setup_for("error", mock, [])[0]["state"]["nested"]["error"], "Unavailable")
        self.assertEqual(sweep.setup_for("empty", mock, ["empty"])[1], ["--scenario", "empty"])
        self.assertEqual(sweep.setup_for("empty", mock, [])[1], ["--data", "none"])
        with self.assertRaises(ValueError):
            sweep.setup_for("loading", {}, [])

    def test_walks_new_controls_and_restores_hidden_ones(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "walk.loom").write_text("""
state show = true
VStack {
    Button("Change") { show = false }.id("change")
    if show { Button("First") { emit("first") }.id("first") }
    else { Button("Second") { emit("second") }.id("second") }
}
""", encoding="utf-8")
            (root / "simple.loom").write_text('Text("Title")', encoding="utf-8")
            command = [sys.executable, "-B", str(Path(__file__).with_name("drive.py").resolve()),
                       "--all", "--cases", "default,long,loading", "--json", "--duration", "100"]
            result = subprocess.check_output(command, cwd=root, timeout=100, encoding="utf-8")
            rows = [json.loads(line) for line in result.splitlines()]
            summary = rows.pop()
            self.assertEqual((summary["screens"], summary["cases"], summary["actions"]), (2, 6, 3), rows)
            self.assertEqual(summary["unavailable"], 2)
            self.assertFalse([r for r in rows if "refused" in r["problem"] or "LoomDesktop" in r["problem"]])


if __name__ == "__main__":
    unittest.main()
