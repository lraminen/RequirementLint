"""Offline CLI for linting English software requirements."""

from __future__ import annotations

import argparse
from dataclasses import replace
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from .markdown import is_markdown_path, parse_markdown_requirements, remap_finding
from .parser import Requirement, parse_requirements
from .paths import DEFAULT_INCLUDES, display_path, expand_paths
from .performance import check_performance_criteria
from .preprocessing import tokenize_requirement
from .rules import (
    Finding,
    check_imprecise_quantity,
    check_imprecise_quantity_phrases,
    check_vague_wording,
)

if TYPE_CHECKING:
    from .classifier import PredictionExplanation

CLASSIFIER_RULE_ID = "classifier"

_CLASSIFIER_VAGUE_EXPLANATION = (
    "The wording may be open to interpretation; a specific issue could not be identified."
)
_CLASSIFIER_VAGUE_SUGGESTION = (
    "Check that the expected behavior and acceptance criteria are explicit. "
    "Add measurable limits where relevant."
)
_CLASSIFIER_UNKNOWN_EXPLANATION = (
    "There is not enough familiar wording to assess this requirement. "
    "Review its expected behavior and acceptance criteria manually."
)


def collect_rule_findings(requirement: Requirement) -> list[Finding]:
    """Run the deterministic wording, quantity, and performance checks."""
    tokens = tokenize_requirement(requirement)
    findings = check_vague_wording(requirement)
    findings.extend(check_imprecise_quantity(requirement, tokens))
    findings.extend(check_imprecise_quantity_phrases(requirement))
    findings.extend(check_performance_criteria(requirement))
    findings.sort(key=lambda finding: (finding.start, finding.rule_id))
    return findings


def classifier_finding(requirement: Requirement, explanation: PredictionExplanation) -> Finding | None:
    """Turn a model-only review flag into a finding spanning the original line."""
    if explanation.known_feature_count == 0:
        explanation_text = _CLASSIFIER_UNKNOWN_EXPLANATION
        suggestion = _CLASSIFIER_UNKNOWN_EXPLANATION
    elif explanation.label == "vague":
        explanation_text = _CLASSIFIER_VAGUE_EXPLANATION
        suggestion = _CLASSIFIER_VAGUE_SUGGESTION
    else:
        return None
    return Finding(
        rule_id=CLASSIFIER_RULE_ID,
        category="classifier",
        line_number=requirement.line_number,
        start=0,
        end=len(requirement.text),
        phrase=requirement.text,
        explanation=explanation_text,
        suggestion=suggestion,
    )


def parse_source(
    text: str, *, path: str | None = None, markdown: bool | None = None
) -> list[Requirement]:
    """Parse line-based input or Markdown units, depending on the source."""
    if markdown is None:
        markdown = is_markdown_path(path)
    if markdown:
        return parse_markdown_requirements(text, path=path)
    return parse_requirements(text, path=path)


def lint_rules_only(
    text: str, *, path: str | None = None, markdown: bool | None = None
) -> list[Finding]:
    """Lint requirements using deterministic rules only."""
    findings = []
    for requirement in parse_source(text, path=path, markdown=markdown):
        findings.extend(
            remap_finding(finding, requirement)
            for finding in collect_rule_findings(requirement)
        )
    return findings


def lint_text(
    text: str, model, *, path: str | None = None, markdown: bool | None = None
) -> list[Finding]:
    """Lint requirements using rules, then the local classifier."""
    from . import classifier

    requirements = parse_source(text, path=path, markdown=markdown)
    if not requirements:
        return []
    explanations = classifier.explain_predictions(
        model, [requirement.text for requirement in requirements]
    )
    findings = []
    for requirement, explanation in zip(requirements, explanations):
        rule_hits = [
            remap_finding(finding, requirement)
            for finding in collect_rule_findings(requirement)
        ]
        if rule_hits:
            findings.extend(rule_hits)
            continue
        extra = classifier_finding(requirement, explanation)
        if extra is not None:
            findings.append(remap_finding(extra, requirement))
    return findings


def format_finding(finding: Finding, *, advisory: bool = False) -> str:
    """Print path (when present), rule id, original-text offsets, and explanation."""
    if finding.end_line is None:
        span = f"{finding.line_number}:{finding.start}:{finding.end}"
    else:
        span = f"{finding.line_number}:{finding.start}-{finding.end_line}:{finding.end}"
    location = f"{span}:{finding.rule_id}"
    if finding.path:
        location = f"{finding.path}:{location}"
    if advisory and finding.rule_id == CLASSIFIER_RULE_ID:
        return f"{location}: advisory: {finding.explanation}"
    return f"{location}: {finding.explanation}"


def read_input(path: str) -> str:
    if path == "-":
        return sys.stdin.buffer.read().decode("utf-8-sig")
    return read_file(Path(path))


def read_file(file_path: Path) -> str:
    if not file_path.is_file():
        raise FileNotFoundError(f"path not found: {file_path}")
    try:
        return file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise OSError(f"not valid UTF-8: {file_path}") from error


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m requirementlint",
        description=(
            "Lint English software requirements offline. "
            "Reads files, directories, or stdin. Text files and stdin are one "
            "requirement per line. Markdown files use paragraphs and list items; "
            "headings and code blocks are skipped."
        ),
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help=(
            "Requirement files or directories. Directories include Markdown "
            "files by default. Use - or omit the path for stdin. Named files "
            "are always linted. .txt and stdin stay one requirement per line."
        ),
    )
    parser.add_argument(
        "--include",
        action="append",
        metavar="GLOB",
        help=(
            "Glob of files to include when expanding directories. Repeatable. "
            "Replaces the default "
            + " ".join(DEFAULT_INCLUDES)
            + ". Named files are always linted. Globs match paths relative "
            "to the current directory using forward slashes."
        ),
    )
    parser.add_argument(
        "--exclude",
        action="append",
        metavar="GLOB",
        help=(
            "Glob of files to skip when expanding directories. Repeatable. "
            "Named files are still linted. Walking also skips .git, virtualenvs, "
            "__pycache__, node_modules, and other hidden directories."
        ),
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--rules-only",
        action="store_true",
        help=(
            "Run deterministic wording, quantity, and performance rules only. "
            "Does not load the classifier or import scikit-learn. "
            "A trained model is not required. Cannot be combined with --advisory."
        ),
    )
    mode.add_argument(
        "--advisory",
        action="store_true",
        help=(
            "Run the built-in rules and the local classifier. Classifier-only "
            "findings and unfamiliar vocabulary are labeled advisory, keep the "
            "original line and offsets, and exit 0. Rule findings still exit 1. "
            "Unlike --rules-only, this loads the classifier and requires a "
            "trained model. Unlike the default, classifier advice does not fail "
            "the check. Cannot be combined with --rules-only."
        ),
    )
    return parser


def _lint_text(
    text: str,
    *,
    rules_only: bool,
    model,
    path: str | None = None,
    markdown: bool | None = None,
) -> list[Finding]:
    if rules_only:
        return lint_rules_only(text, path=path, markdown=markdown)
    return lint_text(text, model, path=path, markdown=markdown)


def _scan_files(
    files: list[Path],
    *,
    rules_only: bool,
    model,
    cwd: Path,
) -> list[Finding]:
    loaded: list[tuple[Path, str]] = []
    errors: list[str] = []
    for file_path in files:
        try:
            loaded.append((file_path, read_file(file_path)))
        except OSError as error:
            detail = str(error) or type(error).__name__
            errors.append(detail)
    if errors:
        raise OSError("\n".join(f"error: {detail}" for detail in errors))
    findings: list[Finding] = []
    for file_path, text in loaded:
        source = display_path(file_path, cwd=cwd)
        file_findings = _lint_text(
            text,
            rules_only=rules_only,
            model=model,
            path=source,
            markdown=is_markdown_path(file_path),
        )
        for finding in file_findings:
            findings.append(replace(finding, path=source))
    findings.sort(
        key=lambda finding: (
            finding.path or "",
            finding.line_number,
            finding.start,
            finding.rule_id,
        )
    )
    return findings


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        if not args.rules_only:
            from . import classifier

            if not classifier.MODEL_PATH.is_file():
                print(
                    f"error: trained classifier not found at {classifier.MODEL_PATH}",
                    file=sys.stderr,
                )
                return 2
        paths = list(args.paths)
        if "-" in paths and len(paths) > 1:
            print("error: stdin (-) cannot be combined with file paths", file=sys.stderr)
            return 2
        model = None if args.rules_only else classifier.load_model()
        if not paths or paths == ["-"]:
            findings = _lint_text(
                read_input("-"), rules_only=args.rules_only, model=model
            )
        else:
            cwd = Path.cwd()
            files = expand_paths(
                paths,
                include=args.include,
                exclude=args.exclude,
                cwd=cwd,
            )
            findings = _scan_files(
                files, rules_only=args.rules_only, model=model, cwd=cwd
            )
        for finding in findings:
            print(format_finding(finding, advisory=args.advisory))
        if findings:
            sys.stdout.flush()
    except Exception as error:
        detail = str(error) or type(error).__name__
        if not detail.startswith("error:"):
            detail = f"error: {detail}"
        print(detail, file=sys.stderr)
        return 2
    if args.advisory:
        if any(finding.rule_id != CLASSIFIER_RULE_ID for finding in findings):
            return 1
        return 0
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
