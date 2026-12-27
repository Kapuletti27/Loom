import json
from pathlib import Path
import unittest

from overlay_3437 import DOCUMENT, PACKAGE, PAGES, RENDERER, overlays

SOURCE = Path(__file__).resolve().parent / "source"


def inputs(variant):
    return [(SOURCE / p).read_bytes() for p in (
        "Package.swift", "StartPages.swift", "storage.usage.loom", f"Access.{variant}.swift",
    )]


class OverlayTest(unittest.TestCase):
    def test_same_probe_and_page_in_both_comparisons(self):
        base, fixed = (overlays(v, *inputs(v)) for v in ("base", "fixed"))
        path = "packages/Loom/" + RENDERER
        self.assertEqual(set(base), {PACKAGE, PAGES, DOCUMENT, path, "pages.jsonl"})
        self.assertEqual({p for p in base if base[p] != fixed[p]}, {path})
        suffixes = [out[path][len(inputs(v)[3]):] for v, out in (("base", base), ("fixed", fixed))]
        self.assertEqual(suffixes[0], suffixes[1])
        self.assertNotIn(b"__DATA_AFTER__", suffixes[0])
        [page] = base["pages.jsonl"].splitlines()
        self.assertEqual(json.loads(page)["state"]["tab"], "peers")
        self.assertEqual(base[PAGES].count(b"advanceSegment3437(page)"), 1)

    def test_wrong_engine_and_client_files_fail_closed(self):
        package, pages, doc, access = inputs("fixed")
        with self.assertRaises(ValueError):
            overlays("base", package, pages, doc, access)
        for values in ((package + b"\n", pages, doc, access), (package, pages + b"\n", doc, access),
                       (package, pages, doc + b"\n", access)):
            with self.subTest(), self.assertRaises(ValueError):
                overlays("fixed", *values)
