"""Offline CLI for linting English software requirements."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from .parser import Requirement, parse_requirements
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


def lint_rules_only(text: str) -> list[Finding]:
    """Lint one requirement per line using deterministic rules only."""
    findings = []
    for requirement in parse_requirements(text):
        findings.extend(collect_rule_findings(requirement))
    return findings


def lint_text(text: str, model) -> list[Finding]:
    """Lint one requirement per line using rules, then the local classifier."""
    from . import classifier

    requirements = parse_requirements(text)
    if not requirements:
        return []
    explanations = classifier.explain_predictions(
        model, [requirement.text for requirement in requirements]
    )
    findings = []
    for requirement, explanation in zip(requirements, explanations):
        rule_hits = collect_rule_findings(requirement)
        if rule_hits:
            findings.extend(rule_hits)
            continue
        extra = classifier_finding(requirement, explanation)
        if extra is not None:
            findings.append(extra)
    return findings


def format_finding(finding: Finding) -> str:
    """Print rule id, original-text offsets, and the existing explanation."""
    return (
        f"{finding.line_number}:{finding.start}:{finding.end}:{finding.rule_id}: "
        f"{finding.explanation}"
    )


def read_input(path: str) -> str:
    if path == "-":
        return sys.stdin.buffer.read().decode("utf-8-sig")
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"requirements file not found: {file_path}")
    return file_path.read_text(encoding="utf-8-sig")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m requirementlint",
        description=(
            "Lint English software requirements offline. "
            "Reads a file or stdin, one requirement per line."
        ),
    )
    parser.add_argument(
        "path",
        nargs="?",
        default="-",
        help="Requirements file (one English requirement per line). Use - for stdin.",
    )
    parser.add_argument(
        "--rules-only",
        action="store_true",
        help=(
            "Run deterministic wording, quantity, and performance rules only. "
            "Does not load the classifier or import scikit-learn. "
            "A trained model is not required."
        ),
    )
    return parser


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
        text = read_input(args.path)
        if args.rules_only:
            findings = lint_rules_only(text)
        else:
            model = classifier.load_model()
            findings = lint_text(text, model)
        for finding in findings:
            print(format_finding(finding))
        if findings:
            sys.stdout.flush()
    except Exception as error:
        detail = str(error) or type(error).__name__
        print(f"error: {detail}", file=sys.stderr)
        return 2
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
