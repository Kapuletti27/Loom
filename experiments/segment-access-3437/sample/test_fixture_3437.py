import json
import unittest
from pathlib import Path

from fixture_3437 import DOCUMENT_BLOB, FIXED_DATA, LIVE_DATA, PAGE_ID, git_blob, patch_document, row

BASE = Path(__file__).parent

class CatalogFixtureTests(unittest.TestCase):
    def test_exact_source_and_test_only_override(self):
        source = (BASE / "source/storage.usage.loom").read_bytes()
        self.assertEqual(git_blob(source), DOCUMENT_BLOB)
        changed = patch_document(source)
        self.assertNotIn(LIVE_DATA.encode(), changed)
        self.assertEqual(changed.replace(FIXED_DATA.encode(), LIVE_DATA.encode(), 1), source)

    def test_changed_source_is_rejected(self):
        with self.assertRaises(ValueError):
            patch_document(b"unrelated")

    def test_start_pages_accepts_the_id_and_state_contract(self):
        pages = (BASE / "source/StartPages.swift").read_bytes()
        document = (BASE / "source/storage.usage.loom").read_bytes()
        self.assertEqual(git_blob(pages), "03fd7343314f15be393a87ba3adb5ee416b4f229")
        self.assertIn(b'page["id"]?.asString', pages)
        self.assertIn(b'page["state"]', pages)
        self.assertIn(b'requires account', document)
        self.assertIn(b'["id": id, "title": tabTitle(id)]', document)
        self.assertIn(b'SegmentPicker(titles: map(tabs, id =>', document)

    def test_page_list_and_expected_tab_ids(self):
        lines = (BASE / "storage.usage.pages.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(line) for line in lines], [row(True), row(False)])
        for line, expected in zip(lines, (["peers", "media", "files"], ["peers", "files"])):
            value = json.loads(line)
            self.assertEqual(value["id"], PAGE_ID)
            self.assertNotIn("peer", value)
            data = value["state"]["data"]
            self.assertTrue(data["ready"])
            self.assertFalse(data["editing"])
            self.assertEqual(data["tabs"], expected)

if __name__ == "__main__":
    unittest.main()
