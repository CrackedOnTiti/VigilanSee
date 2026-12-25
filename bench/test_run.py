"""Synthetic checks. No system services, demo files or downloads required."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import run


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        self.root = self.work / "demos"
        self.root.mkdir()
        self.manifest = self.work / "SHA256SUMS"
        self.a, self.b = (self.root / name for name in ("map 1.dem", "map2.dem"))
        self.a.write_bytes(b"a")
        self.b.write_bytes(b"b")
        self.manifest.write_text("".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in (self.a, self.b)))

    def test_isolated_copy(self):
        files = run.inventory(self.root, self.manifest)
        run.stage(self.root, files, self.work / "inputs")
        self.a.write_bytes(b"changed")
        self.assertEqual((self.work / "inputs" / self.a.name).read_bytes(), b"a")

    def test_hash_mismatch(self):
        self.a.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            run.stage(self.root, run.inventory(self.root, self.manifest), self.work / "inputs")

    def test_exact_list(self):
        (self.root / "extra.dem").touch()
        with self.assertRaises(ValueError):
            run.inventory(self.root, self.manifest)

    def test_refuses_symlink(self):
        self.a.unlink()
        self.a.symlink_to(self.b)
        with self.assertRaises(ValueError):
            run.inventory(self.root, self.manifest)

    def test_scan_failure_blocks_extraction(self):
        with patch.object(run, "scan", side_effect=[(False, 1, None), (True, 1, 1024)]) as timed:
            with self.assertRaisesRegex(ValueError, "two successful scans"):
                run.measure(SimpleNamespace(intake=self.root), self.work, [(1, self.a), (2, self.b)], lambda _: None)
            self.assertEqual(timed.call_count, 2)

    def test_manifest_rejects_unsafe_names_and_duplicate_content(self):
        lines = self.manifest.read_text().splitlines()
        for other in ("../bad.dem", "/absolute.dem", "Singapore.dem"):
            self.manifest.write_text(lines[0] + "\n" + lines[1].replace("map2.dem", other))
            with self.assertRaisesRegex(ValueError, "invalid or duplicate"):
                run.inventory(self.root, self.manifest)
        self.manifest.write_text(lines[0] + "\n" + lines[0].replace(self.a.name, self.b.name))
        with self.assertRaisesRegex(ValueError, "invalid or duplicate"):
            run.inventory(self.root, self.manifest)

    def test_missing_prerequisites_are_reported_together(self):
        args = SimpleNamespace(services=["portal", "api", "api"], parser=self.root, intake=self.root,
                               extract=["uv", "absent"], demos=self.root, manifest=self.manifest)
        self.manifest.unlink()
        with patch.object(run, "command", side_effect=FileNotFoundError), self.assertRaises(ValueError) as error:
            run.preflight(args, self.work, lambda _: None)
        for reason in ("services", "manifest", "ClamAV image", "rootless Podman", "extractor dependencies"):
            self.assertIn(reason, str(error.exception))

    def test_different_bytes_at_equal_sizes_fail_the_run(self):
        def extract(cmd, _):
            out = Path(cmd[cmd.index("--out") + 1])
            out.mkdir()
            for name in ("demo", "events", "ticks"):
                data = b"b" if name == "events" and out.name == "out-2-2" else b"a"
                (out / f"{name}.parquet").write_bytes(data)
            return 0.2, 10, 1

        with (
            patch.object(run, "scan", return_value=(True, 1, 1024)),
            patch.object(run, "timed", extract),
            self.assertRaisesRegex(ValueError, "D2: serial and parallel outputs differ for events"),
        ):
            run.measure(SimpleNamespace(intake=self.root, extract=[]), self.work, [(1, self.a), (2, self.b)], lambda _: None)

    def test_extraction_only_verifies_inputs_without_scanner_tools(self):
        script = self.work / "extract_ticks.py"
        script.write_text("# /// script\n# ///\n")
        args = SimpleNamespace(services=None, parser=self.root, intake=None, extract=["uv", script],
                               demos=self.root, manifest=self.manifest)
        log = []

        def available(tool):
            self.assertNotIn(tool, ("rustc", "podman"))
            return True

        def command(tool, *_):
            self.assertIn(tool, ("git", "uv", "/usr/bin/time", "findmnt"))
            return "GNU time" if tool == "/usr/bin/time" else "ok"

        with patch.object(run.shutil, "which", available), patch.object(run, "command", command):
            files = run.preflight(args, self.work, log.append)
            self.assertEqual([p.read_bytes() for _, p in files], [b"a", b"b"])
            self.assertEqual(sum("SHA-256" in line for line in log), 2)
            self.assertTrue(any("Virus scan skipped" in line for line in log))
            self.a.write_bytes(b"changed")
            (self.work / "other").mkdir()
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                run.preflight(args, self.work / "other", log.append)

    @staticmethod
    def fake_extractor():
        script = (
            "import sys, pathlib; out=pathlib.Path(sys.argv[3]); out.mkdir(); "
            "[(out / (n+'.parquet')).write_bytes(b'a') for n in ('ticks','events','demo')]"
        )
        return [sys.executable, "-c", script]

    def test_extraction_only_runs_both_batches(self):
        log = []
        args = SimpleNamespace(intake=None, extract=self.fake_extractor())
        with patch.object(run, "scan", side_effect=AssertionError):
            run.measure(args, self.work, [(1, self.a), (2, self.b)], log.append)
        self.assertEqual(sum("host peak" in line for line in log), 2)
        self.assertIn("byte for byte", log[-1])

    def test_scan_failure_category(self):
        launcher = self.work / "scan"
        for code, reason in [(11, "unverified"), (15, "Podman failure"), (99, "unknown")]:
            with self.subTest(code=code):
                launcher.write_text(f"#!/bin/sh\nexit {code}\n")
                launcher.chmod(0o700)
                log = []
                clean, _, _ = run.scan(launcher, self.a, log.append)
                self.assertFalse(clean)
                self.assertEqual(log, [f"  - Scan stopped ({reason})."])

    def test_timing_and_output(self):
        scan = self.work / "scan"
        scan.write_text("#!/bin/sh\nexit 0\n")
        scan.chmod(0o700)
        log = []
        run.measure(SimpleNamespace(intake=self.root, extract=self.fake_extractor()),
                    self.work, [(1, self.a), (2, self.b)], log.append, parallel_first=True)
        headings = [line for line in log if "## Extraction" in line]
        self.assertIn("2 concurrent", headings[0])
        self.assertIn("1 concurrent", headings[1])
        digest = hashlib.sha256(b"a").hexdigest()
        self.assertEqual(sum(digest in line for line in log), 6)
        self.assertEqual(sum("3 bytes" in line for line in log), 4)
        self.assertIn("byte for byte", log[-1])
        self.assertEqual(sum("host peak" in line for line in log), 4)
        self.assertEqual(sum("ClamAV peak RSS unavailable" in line for line in log), 2)


if __name__ == "__main__":
    unittest.main()
