"""Markdown unit extraction and original-offset remapping."""

from pathlib import Path
from tempfile import TemporaryDirectory
from io import BytesIO, StringIO
from unittest import mock
import unittest

from requirementlint.cli import format_finding, lint_rules_only, main
from requirementlint.markdown import parse_markdown_requirements, remap_finding
from requirementlint.parser import parse_requirements
from requirementlint.rules import Finding


def _span(text: str, line_number: int, start: int, end: int) -> str:
    line = text.splitlines()[line_number - 1]
    return line[start:end]


class ParseMarkdownRequirementsTests(unittest.TestCase):
    def test_skips_atx_and_setext_headings_including_high_capacity(self):
        text = (
            "# High capacity\n"
            "\n"
            "High capacity\n"
            "=============\n"
            "\n"
            "The service should support high capacity.\n"
        )
        units = parse_markdown_requirements(text)
        self.assertEqual(
            [unit.text for unit in units],
            ["The service should support high capacity."],
        )

    def test_paragraphs_and_list_items_are_units(self):
        text = (
            "The system must encrypt backups.\n"
            "\n"
            "- The checkout must complete seamlessly.\n"
            "- When the user selects Cancel, the system must close the dialog.\n"
        )
        units = parse_markdown_requirements(text)
        self.assertEqual(
            [unit.text for unit in units],
            [
                "The system must encrypt backups.",
                "The checkout must complete seamlessly.",
                "When the user selects Cancel, the system must close the dialog.",
            ],
        )

    def test_joins_wrapped_lines_and_keeps_multi_sentence_units(self):
        text = (
            "The system must encrypt backups. The system must display a confirmation.\n"
            "The confirmation must stay on screen until dismissed.\n"
        )
        units = parse_markdown_requirements(text)
        self.assertEqual(len(units), 1)
        self.assertEqual(
            units[0].text,
            "The system must encrypt backups. The system must display a confirmation. "
            "The confirmation must stay on screen until dismissed.",
        )

    def test_skips_fenced_and_indented_code(self):
        text = (
            "The system must encrypt backups.\n"
            "\n"
            "```\n"
            "The page should load fast.\n"
            "```\n"
            "\n"
            "    The application should load quickly.\n"
            "\n"
            "The interface must be user-friendly.\n"
        )
        units = parse_markdown_requirements(text)
        self.assertEqual(
            [unit.text for unit in units],
            [
                "The system must encrypt backups.",
                "The interface must be user-friendly.",
            ],
        )

    def test_nested_list_items_are_separate_units(self):
        text = (
            "- Parent requirement stays measurable within 2 seconds.\n"
            "  - The nested item should load quickly.\n"
        )
        units = parse_markdown_requirements(text)
        self.assertEqual(len(units), 2)
        self.assertEqual(
            units[1].text, "The nested item should load quickly."
        )


class MarkdownFindingTests(unittest.TestCase):
    def test_heading_high_capacity_stays_clean(self):
        text = "# High capacity\n\nThe system must encrypt backups.\n"
        self.assertEqual(lint_rules_only(text, markdown=True), [])

    def test_wrapped_load_fast_flags_rl003_on_original_line(self):
        text = "The page should load\nfast for 100 concurrent users.\n"
        findings = lint_rules_only(text, markdown=True)
        self.assertEqual(len(findings), 1)
        finding = findings[0]
        self.assertEqual(finding.rule_id, "RL003")
        self.assertEqual(finding.phrase, "fast")
        self.assertEqual(finding.line_number, 2)
        self.assertEqual(_span(text, finding.line_number, finding.start, finding.end), "fast")

    def test_wrapped_list_item_load_fast_uses_content_columns(self):
        text = "- The page should load\n  fast for 100 concurrent users.\n"
        findings = lint_rules_only(text, markdown=True)
        self.assertEqual(len(findings), 1)
        finding = findings[0]
        self.assertEqual(finding.rule_id, "RL003")
        self.assertEqual(finding.line_number, 2)
        self.assertEqual(_span(text, finding.line_number, finding.start, finding.end), "fast")

    def test_phrase_split_across_lines_keeps_both_endpoints(self):
        text = "The service must remain highly\nreliable during peak traffic.\n"
        findings = lint_rules_only(text, path="spec.md")
        self.assertEqual(len(findings), 1)
        finding = findings[0]
        self.assertEqual(finding.rule_id, "RL001")
        self.assertEqual(finding.phrase, "highly reliable")
        self.assertEqual((finding.line_number, finding.start), (1, 24))
        self.assertEqual((finding.end_line, finding.end), (2, 8))
        self.assertTrue(format_finding(finding).startswith("spec.md:1:24-2:8:RL001:"))

    def test_wrapped_phrase_and_following_word_keep_distinct_source_ranges(self):
        text = "# Speed\r\n\r\n> - Café needs low  \r\n>   latency and must load quickly.\r\n"
        latency, speed = lint_rules_only(text, path="spec.md")
        self.assertEqual(latency.phrase, "low latency")
        self.assertTrue(format_finding(latency).startswith("spec.md:3:15-4:11:RL003:"))
        self.assertEqual(speed.phrase, "quickly")
        self.assertTrue(format_finding(speed).startswith("spec.md:4:26:33:RL001:"))

    def test_quoted_label_in_markdown_stays_unflagged(self):
        text = (
            "The system must display the label \"load fast\" on the shortcut button.\n"
        )
        self.assertEqual(lint_rules_only(text, markdown=True), [])

    def test_code_block_load_fast_is_not_flagged(self):
        text = "```\nThe page should load fast.\n```\n"
        self.assertEqual(lint_rules_only(text, markdown=True), [])

    def test_txt_and_stdin_stay_one_requirement_per_line(self):
        wrapped = "The page should load\nfast for 100 concurrent users.\n"
        line_units = parse_requirements(wrapped)
        self.assertEqual([unit.text for unit in line_units], [
            "The page should load",
            "fast for 100 concurrent users.",
        ])
        findings = lint_rules_only(wrapped)
        self.assertEqual(findings, [])

    def test_remap_copies_path_and_keeps_line_findings(self):
        finding = Finding(
            rule_id="RL001",
            category="vague-wording",
            line_number=3,
            start=1,
            end=4,
            phrase="x",
            explanation="e",
            suggestion="s",
        )
        requirement = parse_requirements("abc\n")[0]
        remapped = remap_finding(finding, requirement)
        self.assertEqual(remapped.line_number, 3)
        self.assertEqual((remapped.start, remapped.end), (1, 4))


class MarkdownCliTests(unittest.TestCase):
    def test_markdown_file_uses_units_txt_stays_line_based(self):
        wrapped = "The page should load\nfast for 100 concurrent users.\n"
        with TemporaryDirectory() as directory:
            root = Path(directory)
            md = root / "perf.md"
            txt = root / "perf.txt"
            md.write_text(wrapped, encoding="utf-8")
            txt.write_text(wrapped, encoding="utf-8")
            stdout = StringIO()
            stderr = StringIO()
            with (
                mock.patch("sys.stdout", stdout),
                mock.patch("sys.stderr", stderr),
                mock.patch("sys.stdin", mock.Mock(buffer=BytesIO(b""))),
            ):
                md_code = main(["--rules-only", str(md)])
            md_out = stdout.getvalue()
            stdout = StringIO()
            stderr = StringIO()
            with (
                mock.patch("sys.stdout", stdout),
                mock.patch("sys.stderr", stderr),
                mock.patch("sys.stdin", mock.Mock(buffer=BytesIO(b""))),
            ):
                txt_code = main(["--rules-only", str(txt)])
            txt_out = stdout.getvalue()
        self.assertEqual(md_code, 1)
        self.assertIn("RL003", md_out)
        self.assertIn("perf.md:2:", md_out)
        self.assertEqual(txt_code, 0)
        self.assertEqual(txt_out, "")


if __name__ == "__main__":
    unittest.main()
