import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from run_sample_3437 import run
from test_check_sample import sample


def fake_app(path, valid=True):
    output = sample(False).splitlines()
    path.write_text(
        "#!/usr/bin/env python3\n"
        "import os, pathlib, time\n"
        f"print({output[0]!r}, flush=True)\n"
        "print('segment-3437-capture {\"after_stale\":\"peers\"}', flush=True)\n"
        "ack=pathlib.Path(os.environ['TELEGRAM_3437_CAPTURE_ACK'])\n"
        "for _ in range(200):\n"
        "    if ack.exists(): break\n"
        "    time.sleep(0.005)\n"
        "else: raise SystemExit(1)\n"
        + "".join(f"print({line!r}, flush=True)\n" for line in (output[1:] if valid else ["page-refused storage.usage"]))
    )
    path.chmod(0o700)


class RunTest(unittest.TestCase):
    @staticmethod
    def frame(env, dest):
        assert not Path(env["TELEGRAM_3437_CAPTURE_ACK"]).exists()
        dest.write_bytes(b"mock")

    def test_recognizes_capture_then_valid_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / "Telegram"
            fake_app(app)
            with patch("run_sample_3437.capture", side_effect=self.frame):
                result = run(app, root / "pages.jsonl", "fixed", root / "out")
            self.assertEqual(result["after_stale"], "peers")
            self.assertTrue((root / "out" / "after-stale.png").is_file())
            self.assertEqual(json.loads((root / "out" / "result.json").read_text()), result)

    def test_drops_capture_when_page_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / "Telegram"
            fake_app(app, valid=False)
            with patch("run_sample_3437.capture", side_effect=self.frame):
                with self.assertRaises(ValueError):
                    run(app, root / "pages.jsonl", "fixed", root / "out")
            self.assertEqual(list((root / "out").iterdir()), [])
