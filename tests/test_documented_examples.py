"""Run the numbered examples in docs/examples.md against the built-in rules."""

from pathlib import Path
import unittest

from requirementlint.cli import lint_rules_only


ROOT = Path(__file__).resolve().parents[1]


class DocumentedRuleTests(unittest.TestCase):
    def test_numbered_examples_match_rules_and_sample(self):
        document = (ROOT / "docs/examples.md").read_text(encoding="utf-8")
        # Only the numbered table has this header. Keep prose out of assertions.
        tables = [block for block in document.split("\n\n") if block.startswith("| ID ")]
        self.assertEqual(len(tables), 1, "Expected one numbered rule table in docs/examples.md")
        rows = tables[0].splitlines()[2:]  # Skip the header and Markdown separator.
        self.assertGreaterEqual(len(rows), 13)
        requirements = []
        for row in rows:
            example, text, rule, phrase, _ = (cell.strip() for cell in row[1:-1].split("|"))
            requirements.append(text)
            with self.subTest(example=example, text=text):
                self.assertEqual(example, f"E{len(requirements):02d}")
                findings = lint_rules_only(text)
                if rule == "None":
                    self.assertEqual(phrase, "—")
                    self.assertEqual(findings, [])
                    continue
                self.assertEqual([(f.rule_id, f.phrase) for f in findings], [(rule, phrase)])
                finding = findings[0]
                self.assertEqual(text[finding.start:finding.end], phrase)

        sample = (ROOT / "requirements-sample.txt").read_text(encoding="utf-8")
        self.assertEqual(sample.splitlines(), requirements[:8])
