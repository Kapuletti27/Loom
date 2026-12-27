"""Run one full Debug TelegramHost comparison under a private Xvfb display."""
import argparse
import json
import os
from pathlib import Path
from queue import Empty, Queue
import struct
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic

from check_sample import verify

CAPTURE = "segment-3437-capture "


def capture(environment, destination):
    subprocess.run(["import", "-window", "root", "png:" + str(destination)],
                   env=environment, timeout=4, check=True, stdout=subprocess.DEVNULL)
    with destination.open("rb") as shot:
        header = shot.read(24)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError("no PNG frame")
    width, height = struct.unpack(">II", header[16:24])
    if width < 1000 or height < 700:
        raise ValueError("unexpected display dimensions")


def run(app, pages, variant, output):
    output.mkdir(exist_ok=False)
    with TemporaryDirectory(prefix="telegram-3437-") as temp:
        root = Path(temp)
        for name in ("cache", "config", "data", "profile", "fixtures"):
            (root / name).mkdir()
        ack = root / "ack"
        env = dict(os.environ, HOME=temp, XDG_CACHE_HOME=str(root / "cache"),
                   XDG_CONFIG_HOME=str(root / "config"), XDG_DATA_HOME=str(root / "data"),
                   GDK_BACKEND="x11", LIBGL_ALWAYS_SOFTWARE="1",
                   TELEGRAM_3437_CAPTURE_ACK=str(ack))
        cmd = ["stdbuf", "-oL", "-eL", str(app.resolve()), "--root", str(root / "profile"),
               "--sample", str(root / "fixtures"), "--pages", str(pages.resolve()),
               "--day", "--size", "1200x780"]
        lines = Queue()
        captured = False
        deadline = monotonic() + 150
        shot = output / "after-stale.png"
        with subprocess.Popen(cmd, cwd=temp, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, errors="replace") as proc:
            def consume():
                for line in proc.stdout:
                    lines.put(line)
                lines.put(None)

            Thread(target=consume, daemon=True).start()
            try:
                with (root / "private.log").open("w", encoding="utf-8") as log:
                    while True:
                        try:
                            line = lines.get(timeout=max(0, deadline - monotonic()))
                        except Empty:
                            raise TimeoutError("sample did not finish within 150 seconds") from None
                        if line is None:
                            break
                        log.write(line)
                        if CAPTURE in line:
                            state = json.loads(line.split(CAPTURE, 1)[1])
                            expected = "files" if variant == "base" else "peers"
                            if captured or state != {"after_stale": expected}:
                                raise ValueError("unexpected screenshot cue")
                            capture(env, shot)
                            captured = True
                            ack.touch(exist_ok=False)
                if proc.wait(timeout=5) != 0 or not captured:
                    raise ValueError("sample failed to exit or to provide a screenshot")
                result = verify((root / "private.log").read_text(), variant)
            except BaseException:
                if proc.poll() is None:
                    proc.kill()
                shot.unlink(missing_ok=True)
                raise
        (output / "result.json").write_text(json.dumps(result, sort_keys=True) + "\n")
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=("base", "fixed"))
    parser.add_argument("app", type=Path)
    parser.add_argument("pages", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        result = run(args.app, args.pages, args.variant, args.output)
    except (ValueError, TimeoutError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Sample runner failed: {exc}\n")
    print(json.dumps(result, sort_keys=True))
