"""Path expansion, glob matching, and stable ordering."""

from pathlib import Path
import unittest

from requirementlint.paths import (
    DEFAULT_INCLUDES,
    display_path,
    expand_paths,
    matches_glob,
)


class MatchesGlobTests(unittest.TestCase):
    def test_default_markdown_patterns_cover_root_and_nested_files(self):
        for pattern in DEFAULT_INCLUDES:
            with self.subTest(pattern=pattern):
                suffix = ".md" if pattern.endswith(".md") else ".markdown"
                self.assertTrue(matches_glob(f"overview{suffix}", pattern))
                self.assertTrue(matches_glob(f"nested/overview{suffix}", pattern))
                self.assertTrue(matches_glob(f"a/b/overview{suffix}", pattern))
                self.assertFalse(matches_glob("overview.txt", pattern))

    def test_star_md_matches_any_depth(self):
        self.assertTrue(matches_glob("overview.md", "*.md"))
        self.assertTrue(matches_glob("nested/overview.md", "*.md"))

    def test_directory_prefix_exclude(self):
        self.assertTrue(matches_glob("specs/drafts/a.md", "**/drafts/**"))
        self.assertTrue(matches_glob("drafts/a.md", "**/drafts/**"))
        self.assertFalse(matches_glob("specs/a.md", "**/drafts/**"))


class ExpandPathsTests(unittest.TestCase):
    def _write(self, root: Path, relative: str, text: str = "ok\n") -> Path:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_named_files_are_kept_regardless_of_include_and_exclude(self):
        with self._temp() as root:
            txt = self._write(root, "notes.txt")
            md = self._write(root, "skip.md")
            files = expand_paths(
                [txt, md],
                include=["**/*.md"],
                exclude=["**/*.md"],
                cwd=root,
            )
            self.assertEqual(
                [display_path(path, cwd=root) for path in files],
                ["notes.txt", "skip.md"],
            )

    def test_directory_uses_default_markdown_include_and_sorted_order(self):
        with self._temp() as root:
            self._write(root, "z.md")
            self._write(root, "a/b.md")
            self._write(root, "readme.txt")
            self._write(root, "nested/c.markdown")
            files = expand_paths([root], cwd=root)
            self.assertEqual(
                [display_path(path, cwd=root) for path in files],
                ["a/b.md", "nested/c.markdown", "z.md"],
            )

    def test_include_replaces_default_and_exclude_filters_directory_hits(self):
        with self._temp() as root:
            self._write(root, "keep.txt")
            self._write(root, "drafts/hidden.txt")
            self._write(root, "notes.md")
            files = expand_paths(
                [root],
                include=["**/*.txt"],
                exclude=["**/drafts/**"],
                cwd=root,
            )
            self.assertEqual(
                [display_path(path, cwd=root) for path in files],
                ["keep.txt"],
            )

    def test_duplicate_paths_are_unique(self):
        with self._temp() as root:
            md = self._write(root, "a.md")
            files = expand_paths([md, root / "a.md", root], cwd=root)
            self.assertEqual([display_path(path, cwd=root) for path in files], ["a.md"])

    def test_skips_git_and_hidden_directories(self):
        with self._temp() as root:
            self._write(root, "keep.md")
            self._write(root, ".git/hooks.md")
            self._write(root, ".hidden/secret.md")
            self._write(root, "node_modules/pkg.md")
            files = expand_paths([root], cwd=root)
            self.assertEqual(
                [display_path(path, cwd=root) for path in files],
                ["keep.md"],
            )

    def test_missing_path_raises(self):
        with self._temp() as root:
            with self.assertRaises(FileNotFoundError) as caught:
                expand_paths([root / "missing.md"], cwd=root)
            self.assertIn("not found", str(caught.exception))

    def _temp(self):
        from tempfile import TemporaryDirectory

        class _Ctx:
            def __enter__(self):
                self._ctx = TemporaryDirectory()
                return Path(self._ctx.__enter__())

            def __exit__(self, *args):
                return self._ctx.__exit__(*args)

        return _Ctx()


if __name__ == "__main__":
    unittest.main()
