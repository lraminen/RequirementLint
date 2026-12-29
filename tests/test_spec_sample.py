"""Scan the nested Markdown sample repository."""

from io import BytesIO, StringIO
import os
from pathlib import Path
from unittest import mock
import unittest

from requirementlint.classifier import PROJECT_ROOT
from requirementlint.cli import main

SAMPLE_ROOT = PROJECT_ROOT / "samples" / "spec-repo"
EXPECTED_FINDINGS = (
    "samples/spec-repo/features/lists.md:5:2:12:RL001:",
    "samples/spec-repo/performance/load.md:4:0:4:RL003:",
)
CLEAN_FILES = (
    SAMPLE_ROOT / "overview.md",
    SAMPLE_ROOT / "features" / "quoting.md",
    SAMPLE_ROOT / "features" / "snippets.md",
    SAMPLE_ROOT / "README.md",
)


class SpecSampleTests(unittest.TestCase):
    def _run(self, argv: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
        stdout = StringIO()
        stderr = StringIO()
        previous = Path.cwd()
        target = cwd or PROJECT_ROOT
        try:
            os.chdir(target)
            with (
                mock.patch("sys.stdout", stdout),
                mock.patch("sys.stderr", stderr),
                mock.patch("sys.stdin", mock.Mock(buffer=BytesIO(b""))),
            ):
                code = main(["--rules-only", *argv])
        finally:
            os.chdir(previous)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_sample_repo_is_mixed_clean_and_flagged(self):
        code, stdout, stderr = self._run(["samples/spec-repo"])
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        lines = stdout.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith(EXPECTED_FINDINGS[0]))
        self.assertTrue(lines[1].startswith(EXPECTED_FINDINGS[1]))
        self.assertIn("'fast'", lines[1])
        for path in (
            "overview.md",
            "quoting.md",
            "snippets.md",
            "README.md",
        ):
            self.assertNotIn(path, stdout)

    def test_high_capacity_heading_stays_clean_and_wrap_flags_fast(self):
        heading = (SAMPLE_ROOT / "overview.md").read_text(encoding="utf-8")
        self.assertIn("# High capacity", heading)
        code, stdout, stderr = self._run(["samples/spec-repo/overview.md"])
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")

        load = (SAMPLE_ROOT / "performance" / "load.md").read_text(encoding="utf-8")
        self.assertIn("The page should load\nfast for 100 concurrent users.", load)
        code, stdout, stderr = self._run(["samples/spec-repo/performance/load.md"])
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        self.assertTrue(
            stdout.startswith("samples/spec-repo/performance/load.md:4:0:4:RL003:")
        )

    def test_clean_files_exit_0(self):
        argv = [str(path.relative_to(PROJECT_ROOT).as_posix()) for path in CLEAN_FILES]
        code, stdout, stderr = self._run(argv)
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")

    def test_unreadable_file_in_scan_exits_2(self):
        readable = SAMPLE_ROOT / "overview.md"
        blocked = SAMPLE_ROOT / "performance" / "load.md"
        original = __import__("requirementlint.cli", fromlist=["read_file"]).read_file

        def _read(path: Path) -> str:
            if path.resolve() == blocked.resolve():
                raise PermissionError("Permission denied")
            return original(path)

        with mock.patch("requirementlint.cli.read_file", side_effect=_read):
            code, stdout, stderr = self._run(["samples/spec-repo"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("Permission denied", stderr)
        self.assertIn("error:", stderr)

    def test_missing_path_exits_2(self):
        code, stdout, stderr = self._run(["samples/spec-repo/missing.md"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("not found", stderr)


if __name__ == "__main__":
    unittest.main()
