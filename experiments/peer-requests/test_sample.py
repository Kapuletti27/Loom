"""Run with python3 -B -m unittest -v test_sample.py. No network connection or app needed."""

import errno
import json
import struct
import subprocess
import sys
import unittest

import prepare_sample as sample


def log():
    lines = ["page-ready {}"]
    for name, expected in sample.FLAGS.items():
        fields = json.dumps({k: True for k in sorted(expected)})
        lines.extend(["page-opens " + name, sample.MARK + sample.BASE + " " + name + " " + fields, "page-closed " + name])
    return "\n".join(lines + ["page-end"])


class SampleTests(unittest.TestCase):
    def test_complete_trace(self):
        flags = sample.observations(log(), sample.BASE)
        self.assertEqual(set(flags), set(sample.FLAGS))
        self.assertTrue(flags["peer.members"]["previewUpdated"])

    def test_reject_incomplete_or_mixed_evidence(self):
        accepted = log()
        lines = accepted.splitlines()
        cases = [accepted.replace(sample.BASE, "f" * 40, 1), accepted.replace("true", "false", 1),
                 accepted.replace("true", "1", 1), accepted.replace("true", "null", 1),
                 accepted.replace("{", '{"seeded": true,', 2), accepted.replace("previewUpdated", "timeout"),
                 accepted.replace("page-end", "page-refused peer.permissions"),
                 accepted + "\nsample-mutation-refused", accepted + "\npage-action missing",
                 accepted + "\n" + lines[2], "\n".join(lines[:1] + lines[4:7] + lines[1:4] + lines[7:])]
        cases.extend("\n".join(lines[:i] + lines[i + 1:]) for i in range(len(lines)))
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                sample.observations(case, sample.BASE)

    def test_trace_never_prints_fields_or_changes_acceptance(self):
        prefix = "fixture3885-wait-3-108\nfixture3885-seeded\nfixture3885-private\n"
        private = "page-action private\nsample-private\nsample-mutation-refused\n"
        self.assertEqual(sample.trace(prefix + private),
                         ["wait-3-108", "seeded", "page-action", "unknown", "sample-mutation-refused"])
        self.assertEqual(sample.observations(prefix + log(), sample.BASE), sample.observations(log(), sample.BASE))
        with self.assertRaises(ValueError):
            sample.observations(prefix + private + log(), sample.BASE)

    def test_tl_layout(self):
        wire = sample.wire()
        self.assertEqual(struct.unpack("<IIqq", wire["INPUT_CHANNEL"]), (0x77CED9D0, 0xF35AEC28, 7770350, 7770350))
        self.assertEqual(struct.unpack("<IIqqIqq8s", wire["EDIT_RANK"]),
                         (0xA00F32B0, 0x27BCBBFC, 7770350, 7770350, 0xDDE8A54C, 7770351, 7770351, b"\x06Helper\0"))
        self.assertEqual(struct.unpack("<IIqqIqq", wire["LOOKUP_MEMBER"]),
                         (0xA0AB6CC6, 0xF35AEC28, 7770350, 7770350, 0xDDE8A54C, 7770351, 7770351))
        vector = 0x1CB5C415
        self.assertEqual(wire["SINGLE_MEMBER"], struct.pack("<I", 0xDFB80317) + wire["MEMBER_PAGE"][16:])
        self.assertEqual(struct.unpack("<8I", wire["EMPTY_PAGE"]), (0x9AB0FEAF, 0, vector, 0, vector, 0, vector, 0))
        data = wire["MEMBER_PAGE"]
        self.assertEqual(struct.unpack("<6IqI4s4I3Iqq8s", data),
                         (0x9AB0FEAF, 1, vector, 1, 0x1BD54456, 4, 7770351, 1700000100, b"\x03Lab",
                          vector, 0, vector, 1, 0xB1B8CC83, 3, 0, 7770351, 7770351, b"\x05Robin\0\0"))

    def test_patching_is_guarded(self):
        package = '.target(name: "TelegramStart", dependencies: ['
        accounts = "SystemProxyEngineFactory(RustNetworkEngineFactory(), follower: systemProxy)"
        pages = ('import Foundation\nextension TelegramStart {\n    private func advance() {\n'
                 '        if let path = page.path {\n        let next = waiting.removeFirst()\n'
                 '        report("page-shown", result)')
        a, b, c = sample.patched(package, accounts, pages, sample.BASE)
        self.assertEqual(a.count(b"AccountTestSupport"), 1)
        self.assertEqual(b, b"ModerationSampleServer.shared")
        self.assertIn(sample.BASE.encode(), c)
        self.assertNotIn(b"__", c)
        self.assertEqual(c.count(b'.handle("primary"'), 1)
        self.assertIn(b"RANK_CHANGE_FORBIDDEN", c)
        self.assertNotIn(b'.handle("remove"', c)
        for bad in ("", pages * 2, pages.replace("advance", "different")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                sample.patched(package, accounts, bad, sample.BASE)

    def test_network_filter_in_child_only(self):
        # Opening a socket never connects it. Some environments already deny AF_UNIX.
        script = ("import socket,json\nr=[]\n"
                  "for f in (socket.AF_UNIX,socket.AF_INET,socket.AF_INET6):\n"
                  " try: socket.socket(f).close();r.append(0)\n"
                  " except OSError as e: r.append(e.errno)\nprint(json.dumps(r))")
        command = [sys.executable, "-B", "-c", script]
        before = json.loads(subprocess.check_output(command))
        isolated = json.loads(subprocess.check_output(command, preexec_fn=sample.isolate))
        self.assertEqual(isolated, [before[0], errno.EPERM, errno.EPERM])
        self.assertEqual(json.loads(subprocess.check_output(command)), before)


if __name__ == "__main__":
    unittest.main()
