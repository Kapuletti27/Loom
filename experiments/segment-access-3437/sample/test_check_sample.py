import json
import unittest

from check_sample import verify


def sample(reuses, **changes):
    result = dict(before=["peers", "media", "files"], after=["peers", "files"],
                  same_element=True, reused_key=reuses, initial_tab="peers",
                  after_stale="files" if reuses else "peers", after_fresh="peers" if reuses else "files")
    result.update(changes)
    return ("page-opens storage.usage\nsegment-3437-result " + json.dumps(result)
            + "\npage-closed storage.usage\npage-end\n")


class SampleTest(unittest.TestCase):
    def test_base_and_fixed_require_opposite_outcomes(self):
        self.assertTrue(verify(sample(True), "base")["reused_key"])
        self.assertFalse(verify(sample(False), "fixed")["reused_key"])
        for variant, swapped in [("base", False), ("fixed", True)]:
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                verify(sample(swapped), variant)

    def test_guard_against_false_pass(self):
        for change in (dict(same_element=False), dict(after=["peers", "media"]),
                       dict(initial_tab="files"), dict(after_stale="files"),
                       dict(after_fresh="peers"), dict(reused_key=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify(sample(False, **change), "fixed")

    def test_incomplete_duplicate_and_refused_runs(self):
        good = sample(False)
        cases = [good.replace("page-closed storage.usage\n", ""),
                 good.replace("segment-3437-result ", "page-opens storage.usage\nsegment-3437-result "),
                 good.replace("page-end", "page-refused storage.usage\npage-end"),
                 good + "page-end\n"]
        for log in cases:
            with self.subTest(log=log), self.assertRaises(ValueError):
                verify(log, "fixed")
