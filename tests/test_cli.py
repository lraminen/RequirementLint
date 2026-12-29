"""Table-driven checks for the offline requirements CLI."""

from contextlib import ExitStack
from io import BytesIO, StringIO
from pathlib import Path
import runpy
from tempfile import NamedTemporaryFile, TemporaryDirectory
from unittest import mock
import subprocess
import sys
import unittest

import joblib

from requirementlint.classifier import PROJECT_ROOT, PredictionExplanation, create_pipeline
from requirementlint.cli import (
    CLASSIFIER_RULE_ID,
    classifier_finding,
    collect_rule_findings,
    format_finding,
    lint_rules_only,
    lint_text,
    main,
    read_input,
)
from requirementlint.parser import Requirement


def _clear_model() -> PredictionExplanation:
    return PredictionExplanation(
        label="clear",
        contributions=[],
        intercept=0.0,
        remaining_contribution=0.0,
        decision_score=0.0,
        known_feature_count=1,
    )


def _vague_model() -> PredictionExplanation:
    return PredictionExplanation(
        label="vague",
        contributions=[],
        intercept=1.0,
        remaining_contribution=0.0,
        decision_score=1.0,
        known_feature_count=1,
    )


def _unknown_model() -> PredictionExplanation:
    return PredictionExplanation(
        label="clear",
        contributions=[],
        intercept=0.0,
        remaining_contribution=0.0,
        decision_score=0.0,
        known_feature_count=0,
    )


_CLEAR_LINE = (
    "When the user selects Cancel, the system must close the dialog without saving changes."
)
_RULE_LINE = "The application should load quickly."
_UNKNOWN_LINE = "The system must encrypt backups."


class RuleFindingTests(unittest.TestCase):
    def test_sample_and_verify_cases_keep_rule_ids_offsets_and_explanations(self):
        cases = (
            (
                "The application should load quickly.",
                [("RL001", "quickly", "time limit")],
            ),
            (
                "The interface must be user-friendly.",
                [("RL001", "user-friendly", "user task")],
            ),
            (
                "The application should support many users.",
                [("RL002", "many", "concurrent")],
            ),
            (
                "The system should process requests with low latency.",
                [("RL003", "low latency", "maximum latency")],
            ),
            (
                "Under workload W1, at least 95% of dashboard loads must finish within 2 seconds.",
                [],
            ),
            (
                "The system must support 100 concurrent users under workload W1.",
                [],
            ),
            (
                "When the user selects Cancel, the system must close the dialog without saving changes.",
                [],
            ),
            (
                'The system must display the label "Quickly" on the shortcut button.',
                [],
            ),
            (
                "The page should load fast for 100 concurrent users.",
                [("RL003", "fast", "loading time")],
            ),
            (
                'The system must display the label “Quickly” on the shortcut button.',
                [],
            ),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                findings = collect_rule_findings(Requirement(text, 1))
                self.assertEqual(len(findings), len(expected))
                for finding, (rule_id, phrase, detail) in zip(findings, expected):
                    self.assertEqual(finding.rule_id, rule_id)
                    self.assertEqual(finding.phrase, phrase)
                    self.assertEqual(text[finding.start:finding.end], phrase)
                    self.assertEqual(finding.line_number, 1)
                    self.assertTrue(finding.explanation)
                    self.assertIn(detail, finding.explanation + finding.suggestion)
                    self.assertIn(rule_id, format_finding(finding))
                    self.assertIn(f"{finding.start}:{finding.end}", format_finding(finding))
                    self.assertIn(finding.explanation, format_finding(finding))

    def test_quoted_labels_stay_unflagged(self):
        for label in ('"Quickly"', '“Quickly”', '"load fast"'):
            with self.subTest(label=label):
                text = f"The system must display the label {label} on the shortcut button."
                self.assertEqual(collect_rule_findings(Requirement(text, 1)), [])

    def test_blank_lines_are_skipped_and_original_line_numbers_are_kept(self):
        text = "\nThe application should load quickly.\n\nThe interface must be user-friendly.\n"
        model = object()
        with mock.patch(
            "requirementlint.classifier.explain_predictions",
            return_value=[_clear_model(), _clear_model()],
        ):
            findings = lint_text(text, model)
        self.assertEqual(
            [(finding.line_number, finding.rule_id, finding.phrase) for finding in findings],
            [(2, "RL001", "quickly"), (4, "RL001", "user-friendly")],
        )


class ClassifierFindingTests(unittest.TestCase):
    def test_classifier_flag_is_emitted_only_when_rules_are_silent(self):
        text = "When the user selects Cancel, the system must close the dialog without saving changes."
        with mock.patch(
            "requirementlint.classifier.explain_predictions",
            return_value=[_vague_model()],
        ):
            findings = lint_text(text, object())
        self.assertEqual(len(findings), 1)
        finding = findings[0]
        self.assertEqual(finding.rule_id, CLASSIFIER_RULE_ID)
        self.assertEqual((finding.start, finding.end), (0, len(text)))
        self.assertEqual(text[finding.start:finding.end], text)
        self.assertIn("open to interpretation", finding.explanation)

    def test_rule_finding_is_not_replaced_by_a_classifier_flag(self):
        text = "The application should load quickly."
        with mock.patch(
            "requirementlint.classifier.explain_predictions",
            return_value=[_vague_model()],
        ):
            findings = lint_text(text, object())
        self.assertEqual([finding.rule_id for finding in findings], ["RL001"])


class CliExitCodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = create_pipeline()
        cls.model.fit(
            [
                "vague uncertain", "uncertain ambiguous", "vague subjective",
                "clear exact", "exact defined", "clear measurable",
            ],
            ["vague", "vague", "vague", "clear", "clear", "clear"],
        )

    def _run_main(
        self,
        path: str,
        stdin: str | None = None,
        stdin_bytes: bytes | None = None,
    ) -> tuple[int, str, str]:
        with TemporaryDirectory() as directory:
            model_path = Path(directory) / "requirement_classifier.joblib"
            joblib.dump(self.model, model_path)
            if stdin_bytes is None:
                stdin_bytes = ("" if stdin is None else stdin).encode("utf-8")
            stdin_stream = mock.Mock()
            stdin_stream.buffer = BytesIO(stdin_bytes)
            stdout = StringIO()
            stderr = StringIO()
            with (
                mock.patch("requirementlint.classifier.MODEL_PATH", model_path),
                mock.patch("sys.stdin", stdin_stream),
                mock.patch("sys.stdout", stdout),
                mock.patch("sys.stderr", stderr),
            ):
                code = main([path] if path is not None else [])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_findings_exit_1_and_print_rule_offsets(self):
        with NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
            handle.write("The page should load fast for 100 concurrent users.\n")
            path = handle.name
        try:
            code, stdout, stderr = self._run_main(path)
        finally:
            Path(path).unlink()
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        self.assertIn("RL003", stdout)
        text = "The page should load fast for 100 concurrent users."
        start = text.index("fast")
        self.assertIn(f"1:{start}:{start + len('fast')}:RL003:", stdout)

    def test_quoted_label_file_exits_0_when_classifier_is_clear(self):
        text = 'The system must display the label "Quickly" on the shortcut button.\n'
        with NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
            handle.write(text)
            path = handle.name
        try:
            with mock.patch(
                "requirementlint.classifier.explain_predictions",
                return_value=[_clear_model()],
            ):
                code, stdout, stderr = self._run_main(path)
        finally:
            Path(path).unlink()
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")

    def test_stdin_and_empty_lines_match_file_input(self):
        payload = "\nThe application should load quickly.\n\n"
        code, stdout, stderr = self._run_main("-", stdin=payload)
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        self.assertIn("2:", stdout)
        self.assertIn("RL001", stdout)

    def test_missing_file_exits_2(self):
        with TemporaryDirectory() as directory:
            model_path = Path(directory) / "requirement_classifier.joblib"
            joblib.dump(self.model, model_path)
            stderr = StringIO()
            with (
                mock.patch("requirementlint.classifier.MODEL_PATH", model_path),
                mock.patch("sys.stderr", stderr),
            ):
                code = main([str(Path(directory) / "missing.txt")])
        self.assertEqual(code, 2)
        self.assertIn("not found", stderr.getvalue())

    def test_missing_model_exits_2_without_training(self):
        with NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
            handle.write("The application should load quickly.\n")
            path = handle.name
        missing = Path(path).with_name("missing-classifier.joblib")
        stderr = StringIO()
        try:
            with (
                mock.patch("requirementlint.classifier.MODEL_PATH", missing),
                mock.patch("sys.stderr", stderr),
                mock.patch("requirementlint.classifier.create_pipeline") as train,
            ):
                code = main([path])
        finally:
            Path(path).unlink()
        self.assertEqual(code, 2)
        self.assertIn("trained classifier not found", stderr.getvalue())
        train.assert_not_called()

    def test_empty_lines_only_exit_0(self):
        code, stdout, stderr = self._run_main("-", stdin="\n  \n\t\n")
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")

    def test_bom_file_and_stdin_bytes_match_plain_file_findings(self):
        text = "Café menus must load quickly.\n"
        plain = text.encode("utf-8")
        bom = b"\xef\xbb\xbf" + plain
        with NamedTemporaryFile("wb", suffix=".txt", delete=False) as handle:
            handle.write(plain)
            plain_path = handle.name
        with NamedTemporaryFile("wb", suffix=".txt", delete=False) as handle:
            handle.write(bom)
            bom_path = handle.name
        try:
            file_code, file_out, file_err = self._run_main(plain_path)
            bom_code, bom_out, bom_err = self._run_main(bom_path)
            stdin_code, stdin_out, stdin_err = self._run_main("-", stdin_bytes=plain)
            stdin_bom_code, stdin_bom_out, stdin_bom_err = self._run_main(
                "-", stdin_bytes=bom
            )
        finally:
            Path(plain_path).unlink()
            Path(bom_path).unlink()
        self.assertEqual(file_err, "")
        self.assertEqual(bom_err, "")
        self.assertEqual(stdin_err, "")
        self.assertEqual(stdin_bom_err, "")
        self.assertEqual((file_code, bom_code, stdin_code, stdin_bom_code), (1, 1, 1, 1))
        self.assertEqual(stdin_out, stdin_bom_out)
        self.assertTrue(file_out.endswith(stdin_out), file_out)
        self.assertTrue(bom_out.endswith(stdin_out), bom_out)
        start = "Café menus must load quickly.".index("quickly")
        self.assertIn(f"1:{start}:{start + len('quickly')}:RL001:", file_out)
        self.assertIn(f"1:{start}:{start + len('quickly')}:RL001:", stdin_out)

    def test_curly_quoted_label_stdin_bytes_exit_0_when_classifier_is_clear(self):
        text = "The system must display the label “Quickly” on the shortcut button.\n"
        with mock.patch(
            "requirementlint.classifier.explain_predictions",
            return_value=[_clear_model()],
        ):
            code, stdout, stderr = self._run_main("-", stdin_bytes=text.encode("utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")

    def test_import_failure_exits_2_before_cli_starts(self):
        stderr = StringIO()
        with (
            mock.patch.dict("sys.modules", {"requirementlint.cli": None}),
            mock.patch("sys.stderr", stderr),
            self.assertRaises(SystemExit) as caught,
        ):
            runpy.run_module("requirementlint.__main__")
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("error:", stderr.getvalue())

    def test_unexpected_lint_and_format_exceptions_exit_2_with_stderr(self):
        for name in ("lint_text", "format_finding"):
            with self.subTest(name=name), mock.patch(
                f"requirementlint.cli.{name}", side_effect=RuntimeError("unexpected failure")
            ):
                code, stdout, stderr = self._run_main("-", stdin="The page must load quickly.\n")
                self.assertEqual(code, 2)
                self.assertEqual(stdout, "")
                self.assertIn("unexpected failure", stderr)

    def test_stdout_errors_exit_2_with_stderr(self):
        for method in ("write", "flush"):
            failing_stdout = mock.Mock()
            getattr(failing_stdout, method).side_effect = OSError("broken stdout")
            stderr = StringIO()
            with (
                self.subTest(method=method),
                mock.patch("requirementlint.classifier.MODEL_PATH", Path(__file__)),
                mock.patch("requirementlint.classifier.load_model", return_value=self.model),
                mock.patch("sys.stdin", mock.Mock(buffer=BytesIO(
                    "The application should load quickly.\n".encode("utf-8")
                ))),
                mock.patch("sys.stdout", failing_stdout),
                mock.patch("sys.stderr", stderr),
            ):
                self.assertEqual(main(["-"]), 2)
                self.assertIn("broken stdout", stderr.getvalue())

    def test_classifier_only_finding_exits_1_without_advisory_label(self):
        with mock.patch(
            "requirementlint.classifier.explain_predictions",
            return_value=[_vague_model()],
        ):
            code, stdout, stderr = self._run_main("-", stdin=_CLEAR_LINE + "\n")
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        self.assertIn(f"1:0:{len(_CLEAR_LINE)}:{CLASSIFIER_RULE_ID}:", stdout)
        self.assertIn("open to interpretation", stdout)
        self.assertNotIn("advisory", stdout)

    def test_argparse_errors_preserve_argparse_behavior(self):
        stderr = StringIO()
        with mock.patch("sys.stderr", stderr):
            with self.assertRaises(SystemExit) as ctx:
                main(["--unknown-flag"])
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("unrecognized arguments", stderr.getvalue())

        stdout = StringIO()
        stderr = StringIO()
        with mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            with self.assertRaises(SystemExit) as ctx:
                main(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("usage:", stdout.getvalue())
        self.assertEqual(stderr.getvalue(), "")


class ReadInputEncodingTests(unittest.TestCase):
    def test_file_utf8_bom_matches_plain_utf8(self):
        text = "The application should load quickly.\n"
        with NamedTemporaryFile("wb", suffix=".txt", delete=False) as handle:
            handle.write(b"\xef\xbb\xbf" + text.encode("utf-8"))
            bom_path = handle.name
        with NamedTemporaryFile("wb", suffix=".txt", delete=False) as handle:
            handle.write(text.encode("utf-8"))
            plain_path = handle.name
        try:
            bom_text = read_input(bom_path)
            plain_text = read_input(plain_path)
        finally:
            Path(bom_path).unlink()
            Path(plain_path).unlink()
        self.assertEqual(bom_text, plain_text)
        self.assertEqual(bom_text, text)
        self.assertFalse(bom_text.startswith("\ufeff"))

    def test_stdin_decodes_non_ascii_utf8_bytes_not_stringio(self):
        text = "Café menus must load quickly.\n"
        payload = text.encode("utf-8")
        self.assertIn(b"\xc3\xa9", payload)
        with mock.patch("sys.stdin", mock.Mock(buffer=BytesIO(payload))):
            self.assertEqual(read_input("-"), text)

    def test_stdin_bom_bytes_match_file(self):
        text = "Café menus must load quickly.\n"
        payload = b"\xef\xbb\xbf" + text.encode("utf-8")
        with NamedTemporaryFile("wb", suffix=".txt", delete=False) as handle:
            handle.write(payload)
            path = handle.name
        try:
            with mock.patch("sys.stdin", mock.Mock(buffer=BytesIO(payload))):
                from_stdin = read_input("-")
            from_file = read_input(path)
        finally:
            Path(path).unlink()
        self.assertEqual(from_stdin, from_file)
        self.assertEqual(from_stdin, text)


class RulesOnlyCliTests(unittest.TestCase):
    def _run_rules_only(self, path: str, stdin: str | None = None) -> tuple[int, str, str]:
        stdin_bytes = ("" if stdin is None else stdin).encode("utf-8")
        stdin_stream = mock.Mock()
        stdin_stream.buffer = BytesIO(stdin_bytes)
        stdout = StringIO()
        stderr = StringIO()
        with (
            mock.patch("sys.stdin", stdin_stream),
            mock.patch("sys.stdout", stdout),
            mock.patch("sys.stderr", stderr),
        ):
            code = main(["--rules-only", path])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_rules_only_flags_sample_without_a_model(self):
        path = PROJECT_ROOT / "requirements-sample.txt"
        missing = PROJECT_ROOT / "models" / "missing-classifier.joblib"
        with mock.patch("requirementlint.classifier.MODEL_PATH", missing):
            with mock.patch("requirementlint.classifier.create_pipeline") as train:
                with mock.patch("requirementlint.classifier.load_model") as load:
                    code, stdout, stderr = self._run_rules_only(str(path))
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        self.assertIn("RL001", stdout)
        self.assertIn("RL002", stdout)
        self.assertIn("RL003", stdout)
        self.assertNotIn(CLASSIFIER_RULE_ID, stdout)
        train.assert_not_called()
        load.assert_not_called()

    def test_rules_only_exits_0_on_classifier_only_line(self):
        text = "The system must encrypt backups.\n"
        with NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
            handle.write(text)
            path = handle.name
        try:
            code, stdout, stderr = self._run_rules_only(path)
        finally:
            Path(path).unlink()
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")
        self.assertEqual(lint_rules_only(text), [])

    def test_rules_only_missing_file_exits_2(self):
        with TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.txt"
            code, stdout, stderr = self._run_rules_only(str(missing))
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("not found", stderr)

    def test_help_documents_rules_only_and_advisory(self):
        stdout = StringIO()
        with mock.patch("sys.stdout", stdout):
            with self.assertRaises(SystemExit) as raised:
                main(["--help"])
        self.assertEqual(raised.exception.code, 0)
        help_text = stdout.getvalue()
        collapsed = " ".join(help_text.split())
        self.assertIn("--rules-only", help_text)
        self.assertIn("scikit-learn", help_text)
        self.assertIn("--advisory", help_text)
        self.assertIn("--rules-only | --advisory", help_text)
        self.assertIn("Unlike --rules-only", collapsed)
        self.assertIn("Cannot be combined with --rules-only", collapsed)

    def test_rules_only_subprocess_does_not_import_sklearn(self):
        path = PROJECT_ROOT / "requirements-sample.txt"
        script = (
            "import sys\n"
            "from requirementlint.cli import main\n"
            "code = main(['--rules-only', sys.argv[1]])\n"
            "sklearn_loaded = any(\n"
            "    name == 'sklearn' or name.startswith('sklearn.')\n"
            "    for name in sys.modules\n"
            ")\n"
            "classifier_loaded = 'requirementlint.classifier' in sys.modules\n"
            "print('EXIT', code)\n"
            "print('SKLEARN', sklearn_loaded)\n"
            "print('CLASSIFIER', classifier_loaded)\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", script, str(path)],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("EXIT 1", result.stdout)
        self.assertIn("SKLEARN False", result.stdout)
        self.assertIn("CLASSIFIER False", result.stdout)
        self.assertIn("RL001", result.stdout)


class AdvisoryCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = create_pipeline()
        cls.model.fit(
            [
                "vague uncertain", "uncertain ambiguous", "vague subjective",
                "clear exact", "exact defined", "clear measurable",
            ],
            ["vague", "vague", "vague", "clear", "clear", "clear"],
        )

    def _run(
        self,
        argv: list[str],
        *,
        stdin: str | None = None,
        stdin_bytes: bytes | None = None,
        dump_model: bool = True,
        model_path: Path | None = None,
        explanations: list[PredictionExplanation] | None = None,
        explain_side_effect=None,
    ) -> tuple[int, str, str]:
        with TemporaryDirectory() as directory:
            if model_path is None:
                model_path = Path(directory) / "requirement_classifier.joblib"
                if dump_model:
                    joblib.dump(self.model, model_path)
            if stdin_bytes is None:
                stdin_bytes = ("" if stdin is None else stdin).encode("utf-8")
            stdin_stream = mock.Mock()
            stdin_stream.buffer = BytesIO(stdin_bytes)
            stdout = StringIO()
            stderr = StringIO()
            with ExitStack() as stack:
                stack.enter_context(
                    mock.patch("requirementlint.classifier.MODEL_PATH", model_path)
                )
                stack.enter_context(mock.patch("sys.stdin", stdin_stream))
                stack.enter_context(mock.patch("sys.stdout", stdout))
                stack.enter_context(mock.patch("sys.stderr", stderr))
                if explain_side_effect is not None:
                    stack.enter_context(
                        mock.patch(
                            "requirementlint.classifier.explain_predictions",
                            side_effect=explain_side_effect,
                        )
                    )
                elif explanations is not None:
                    stack.enter_context(
                        mock.patch(
                            "requirementlint.classifier.explain_predictions",
                            return_value=explanations,
                        )
                    )
                code = main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_no_findings_exit_0(self):
        code, stdout, stderr = self._run(
            ["--advisory", "-"],
            stdin=_CLEAR_LINE + "\n",
            explanations=[_clear_model()],
        )
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")

    def test_classifier_only_file_is_advisory_and_exits_0(self):
        with NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
            handle.write(_CLEAR_LINE + "\n")
            path = handle.name
        try:
            code, stdout, stderr = self._run(
                ["--advisory", path],
                explanations=[_vague_model()],
            )
        finally:
            Path(path).unlink()
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertIn(
            f"{Path(path).name}:1:0:{len(_CLEAR_LINE)}:{CLASSIFIER_RULE_ID}: advisory:",
            stdout,
        )
        self.assertIn("open to interpretation", stdout)
        finding = classifier_finding(Requirement(_CLEAR_LINE, 1), _vague_model())
        self.assertEqual(finding.phrase, _CLEAR_LINE)
        self.assertEqual((finding.start, finding.end), (0, len(_CLEAR_LINE)))

    def test_classifier_warning_spans_the_entire_markdown_unit(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "review.md"
            path.write_text("- The interface should\n  feel pleasant\n  to users.  \n", encoding="utf-8")
            for flags, expected_code, label in (
                ([], 1, "classifier: The wording"),
                (["--advisory"], 0, "classifier: advisory: The wording"),
            ):
                with self.subTest(flags=flags):
                    code, stdout, stderr = self._run(
                        [*flags, str(path)], explanations=[_vague_model()]
                    )
                    self.assertEqual(code, expected_code)
                    self.assertEqual(stderr, "")
                    self.assertIn(f"review.md:1:2-3:11:{label}", stdout)

    def test_unfamiliar_vocabulary_is_advisory_and_exits_0(self):
        code, stdout, stderr = self._run(
            ["--advisory", "-"],
            stdin=_UNKNOWN_LINE + "\n",
            explanations=[_unknown_model()],
        )
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertIn(
            f"1:0:{len(_UNKNOWN_LINE)}:{CLASSIFIER_RULE_ID}: advisory:",
            stdout,
        )
        self.assertIn("not enough familiar wording", stdout)

    def test_rule_finding_exits_1_without_classifier_duplicate(self):
        code, stdout, stderr = self._run(
            ["--advisory", "-"],
            stdin=_RULE_LINE + "\n",
            explanations=[_vague_model()],
        )
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        self.assertIn("RL001", stdout)
        self.assertNotIn(CLASSIFIER_RULE_ID, stdout)
        self.assertNotIn("advisory", stdout)
        start = _RULE_LINE.index("quickly")
        self.assertIn(f"1:{start}:{start + len('quickly')}:RL001:", stdout)

    def test_mixed_file_prints_rules_and_advisories_and_exits_1(self):
        payload = f"{_RULE_LINE}\n{_CLEAR_LINE}\n"
        code, stdout, stderr = self._run(
            ["--advisory", "-"],
            stdin=payload,
            explanations=[_vague_model(), _vague_model()],
        )
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        start = _RULE_LINE.index("quickly")
        self.assertIn(f"1:{start}:{start + len('quickly')}:RL001:", stdout)
        self.assertIn(
            f"2:0:{len(_CLEAR_LINE)}:{CLASSIFIER_RULE_ID}: advisory:",
            stdout,
        )
        self.assertIn("open to interpretation", stdout)
        self.assertEqual(stdout.count("RL001"), 1)
        self.assertEqual(stdout.count(CLASSIFIER_RULE_ID), 1)

    def test_mixed_files_match_stdin_and_keep_paths(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            rule_path = root / "a_rule.txt"
            advice_path = root / "b_advice.txt"
            rule_path.write_text(_RULE_LINE + "\n", encoding="utf-8")
            advice_path.write_text(_CLEAR_LINE + "\n", encoding="utf-8")

            def fake_explain(model, texts, **kwargs):
                return [_vague_model() for _ in texts]

            code, stdout, stderr = self._run(
                ["--advisory", str(rule_path), str(advice_path)],
                explain_side_effect=fake_explain,
            )
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        start = _RULE_LINE.index("quickly")
        self.assertIn(f"a_rule.txt:1:{start}:{start + len('quickly')}:RL001:", stdout)
        self.assertIn(
            f"b_advice.txt:1:0:{len(_CLEAR_LINE)}:{CLASSIFIER_RULE_ID}: advisory:",
            stdout,
        )

    def test_stdin_classifier_advice_matches_file_offsets(self):
        with NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
            handle.write(_CLEAR_LINE + "\n")
            path = handle.name
        try:
            file_code, file_out, file_err = self._run(
                ["--advisory", path],
                explanations=[_unknown_model()],
            )
            stdin_code, stdin_out, stdin_err = self._run(
                ["--advisory", "-"],
                stdin=_CLEAR_LINE + "\n",
                explanations=[_unknown_model()],
            )
        finally:
            Path(path).unlink()
        self.assertEqual((file_code, stdin_code), (0, 0))
        self.assertEqual((file_err, stdin_err), ("", ""))
        location = f"1:0:{len(_CLEAR_LINE)}:{CLASSIFIER_RULE_ID}: advisory:"
        self.assertTrue(file_out.endswith(stdin_out), (file_out, stdin_out))
        self.assertIn(location, file_out)
        self.assertIn(location, stdin_out)
        self.assertTrue(stdin_out.startswith(location), stdin_out)

    def test_missing_model_exits_2(self):
        with NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
            handle.write(_CLEAR_LINE + "\n")
            path = handle.name
        missing = Path(path).with_name("missing-classifier.joblib")
        try:
            code, stdout, stderr = self._run(
                ["--advisory", path],
                dump_model=False,
                model_path=missing,
            )
        finally:
            Path(path).unlink()
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("trained classifier not found", stderr)

    def test_missing_file_exits_2(self):
        with TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.txt"
            code, stdout, stderr = self._run(["--advisory", str(missing)])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("not found", stderr)

    def test_unreadable_input_exits_2(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "blocked.txt"
            path.write_text(_CLEAR_LINE + "\n", encoding="utf-8")
            with mock.patch(
                "requirementlint.cli.read_file",
                side_effect=PermissionError("Permission denied"),
            ):
                code, stdout, stderr = self._run(["--advisory", str(path)])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("Permission denied", stderr)
        self.assertIn("error:", stderr)

    def test_tool_failure_exits_2(self):
        with mock.patch(
            "requirementlint.cli.lint_text",
            side_effect=RuntimeError("unexpected failure"),
        ):
            code, stdout, stderr = self._run(
                ["--advisory", "-"],
                stdin=_CLEAR_LINE + "\n",
            )
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("unexpected failure", stderr)

    def test_conflicting_flags_are_rejected(self):
        for argv in (
            ["--advisory", "--rules-only", "-"],
            ["--rules-only", "--advisory", "-"],
        ):
            stderr = StringIO()
            with self.subTest(argv=argv), mock.patch("sys.stderr", stderr):
                with self.assertRaises(SystemExit) as caught:
                    main(argv)
            self.assertEqual(caught.exception.code, 2)
            self.assertIn("not allowed with argument", stderr.getvalue())

    def test_format_finding_labels_classifier_advice_only(self):
        advice = classifier_finding(Requirement(_CLEAR_LINE, 1), _vague_model())
        rule = collect_rule_findings(Requirement(_RULE_LINE, 1))[0]
        self.assertIn(":classifier: advisory:", format_finding(advice, advisory=True))
        self.assertIn(_CLEAR_LINE[:20], advice.phrase)
        self.assertEqual((advice.start, advice.end), (0, len(_CLEAR_LINE)))
        self.assertIn("RL001:", format_finding(rule, advisory=True))
        self.assertNotIn("advisory", format_finding(rule, advisory=True))
        self.assertNotIn("advisory", format_finding(advice))


class ScanPathsCliTests(unittest.TestCase):
    def _run(self, argv: list[str], stdin: str | None = None) -> tuple[int, str, str]:
        stdin_bytes = ("" if stdin is None else stdin).encode("utf-8")
        stdin_stream = mock.Mock()
        stdin_stream.buffer = BytesIO(stdin_bytes)
        stdout = StringIO()
        stderr = StringIO()
        with (
            mock.patch("sys.stdin", stdin_stream),
            mock.patch("sys.stdout", stdout),
            mock.patch("sys.stderr", stderr),
        ):
            code = main(["--rules-only", *argv])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_multiple_files_include_paths_and_exit_1_when_any_flag(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            flagged = root / "b_flagged.txt"
            clean = root / "a_clean.txt"
            flagged.write_text("The application should load quickly.\n", encoding="utf-8")
            clean.write_text(
                "The system must support 100 concurrent users under workload W1.\n",
                encoding="utf-8",
            )
            code, stdout, stderr = self._run([str(clean), str(flagged)])
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        self.assertIn("RL001", stdout)
        flagged_line = [line for line in stdout.splitlines() if "RL001" in line][0]
        self.assertIn("b_flagged.txt", flagged_line)
        self.assertNotIn("a_clean.txt", stdout)

    def test_directory_scan_uses_include_and_sorted_paths(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "nested").mkdir()
            (root / "z.md").write_text("The interface must be user-friendly.\n", encoding="utf-8")
            (root / "nested" / "a.md").write_text(
                "The application should load quickly.\n", encoding="utf-8"
            )
            (root / "skip.txt").write_text(
                "The application should load quickly.\n", encoding="utf-8"
            )
            code, stdout, stderr = self._run([str(root)])
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        lines = stdout.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("nested/a.md", lines[0])
        self.assertIn("RL001", lines[0])
        self.assertIn("z.md", lines[1])
        self.assertNotIn("skip.txt", stdout)

    def test_include_txt_and_exclude_drafts(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "drafts").mkdir()
            (root / "keep.txt").write_text(
                "The application should load quickly.\n", encoding="utf-8"
            )
            (root / "drafts" / "hidden.txt").write_text(
                "The interface must be user-friendly.\n", encoding="utf-8"
            )
            code, stdout, stderr = self._run(
                ["--include", "**/*.txt", "--exclude", "**/drafts/**", str(root)]
            )
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        self.assertIn("keep.txt", stdout)
        self.assertNotIn("hidden.txt", stdout)
        self.assertIn("RL001", stdout)

    def test_all_clean_files_exit_0(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.md").write_text(
                "The system must support 100 concurrent users under workload W1.\n",
                encoding="utf-8",
            )
            (root / "b.md").write_text(
                "When the user selects Cancel, the system must close the dialog.\n",
                encoding="utf-8",
            )
            code, stdout, stderr = self._run([str(root)])
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "")

    def test_unreadable_file_exits_2_without_findings(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "blocked.md"
            path.write_text("The application should load quickly.\n", encoding="utf-8")
            with mock.patch(
                "requirementlint.cli.read_file",
                side_effect=PermissionError("Permission denied"),
            ):
                code, stdout, stderr = self._run([str(path)])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("Permission denied", stderr)
        self.assertIn("error:", stderr)

    def test_stdin_with_files_exits_2(self):
        code, stdout, stderr = self._run(["-", "notes.txt"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("stdin", stderr)

    def test_help_documents_include_and_exclude(self):
        stdout = StringIO()
        with mock.patch("sys.stdout", stdout):
            with self.assertRaises(SystemExit) as raised:
                main(["--help"])
        self.assertEqual(raised.exception.code, 0)
        help_text = stdout.getvalue()
        self.assertIn("--include", help_text)
        self.assertIn("--exclude", help_text)
        self.assertIn("**/*.md", help_text)

    def test_sample_file_output_includes_path(self):
        from requirementlint.classifier import PROJECT_ROOT

        code, stdout, stderr = self._run([str(PROJECT_ROOT / "requirements-sample.txt")])
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        self.assertIn("requirements-sample.txt:1:28:35:RL001:", stdout)


class SampleFileTests(unittest.TestCase):
    def test_sample_file_contains_e01_to_e08(self):
        expected = (
            "The application should load quickly.",
            "The interface must be user-friendly.",
            "The application should support many users.",
            "The system should process requests with low latency.",
            "Under workload W1, at least 95% of dashboard loads must finish within 2 seconds.",
            "The system must support 100 concurrent users under workload W1.",
            "When the user selects Cancel, the system must close the dialog without saving changes.",
            'The system must display the label "Quickly" on the shortcut button.',
        )
        path = PROJECT_ROOT / "requirements-sample.txt"
        lines = [
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertEqual(tuple(lines), expected)


if __name__ == "__main__":
    unittest.main()
