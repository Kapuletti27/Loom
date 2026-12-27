"""Local unit tests without a display, a real process or files."""
import unittest
from unittest.mock import patch

import check_idle as idle


class IdleTests(unittest.TestCase):
    def test_stat(self):
        fields = [b"S"] + [b"0"] * 21
        fields[11], fields[12], fields[21] = b"72", b"8", b"1234"
        self.assertEqual(idle.read_stat(b"51 (name ) with spaces) " + b" ".join(fields), 4), (80, 4936))
        fields[0] = b"Z"
        with self.assertRaises(RuntimeError):
            idle.read_stat(b"51 (name) " + b" ".join(fields), 4)

    def test_metrics(self):
        result = idle.summarize([(5, 120, 100), (35, 180, 250), (65, 300, 200)], 100)
        self.assertEqual(result, dict(elapsed_s=60, cpu_s=1.8, cpu_percent_one_core=3, samples=3,
                                      rss_start_kib=100, rss_end_kib=200, rss_peak_kib=250))
        self.assertEqual(idle.summarize([(0, 1, 1), (1, 201, 1)], 100)["cpu_percent_one_core"], 200)
        for bad in [(1, 2, 50), (2, 0, 50), (2, 3, 0)]:
            with self.assertRaises(RuntimeError):
                idle.summarize([(1, 1, 50), bad], 100)

    def test_library(self):
        wanted = (8, 10, 1001)
        path = "/tmp/a b/libloom_gpui.so"
        valid = "3000-5000 r-xp 00001000 08:0a 1001 " + path
        read_only = valid.replace("r-xp", "r--p")
        self.assertEqual(idle.library_path(read_only + "\n" + valid, wanted), path)
        for wrong in ("", read_only, valid.replace("08:0a", "08:01"), valid + " (deleted)",
                      valid + "\n" + valid.replace("1001", "2002")):
            with self.assertRaises(RuntimeError):
                idle.library_path(wrong, wanted)

    def test_visibility(self):
        with patch.object(idle, "run") as run:
            info = b"Width: 1200\nHeight: 780\nMap State: "
            run.side_effect = [info + b"IsViewable", b"42\n"]
            self.assertEqual(idle.window_size("42"), (1200, 780))
            for state in (b"IsUnMapped", b"IsUnviewable"):
                run.side_effect = [info + state]
                self.assertEqual(idle.window_size("42", False), (1200, 780))
            for output, visible in [([info + b"IsUnMapped"], True), ([info + b"IsViewable"], False),
                                    ([info + b"IsViewable", b"55"], True)]:
                run.side_effect = output
                with self.assertRaises(RuntimeError):
                    idle.window_size("42", visible)


if __name__ == "__main__":
    unittest.main()
