# Contributing to RequirementLint

The repository maintainer reviews false positives and decides which phrases the built-in rules should flag. Anyone can propose a change. Explain what a tester could or could not verify from the wording.

## Report a false positive

Check [existing reports](https://github.com/lraminen/RequirementLint/issues) first. If the case is new, open a report with a minimal example, the command or app mode, the finding including its rule ID, and the result you expected. Remove sensitive details. Explain why the wording is intentional and compare the same line with `--rules-only` if possible.

For example, “Fast” can be a preset name or a claim about speed.

| Requirement | Expected built-in rule result |
| --- | --- |
| The page should load fast. | RL003 flags `fast` because there is no time limit. |
| The page should load fast within 2 seconds. | No warning. The limit is attached to the speed claim. |
| Load the Fast preset. | No warning. Fast names the preset. |
| Display the label "Fast". | No warning. The quoted text is a label. |

A warning labeled `classifier` comes from the model. Report it separately from a rule mismatch so reviewers can reproduce it with the same training setup.

## Propose or change a rule

1. Identify the rule and the missing information. RL001 covers vague wording, RL002 covers quantity words, RL003 covers performance claims and RL004 covers quantity phrases.
2. Show a line that should trigger the rule, a clear alternative and a realistic case where the same words should be left alone. Include quoted labels or word boundaries where relevant.
3. Update the [rule examples](docs/examples.md), implementation and regression tests in the same pull request. Check the exact phrase, rule ID, original line number and character positions. Suggestions should describe what the author needs to supply without choosing a target for them.
4. Run the [unit tests](README.md#check-your-own-requirements) and include the results. Ask the maintainer to review any change to which requirements pass or fail.

## When examples and tests disagree

The approved example table defines intended rule behavior. Tests enforce it. If they disagree, show the mismatch to the maintainer before merging. For a regression, fix the code and keep the approved example. For an intentional change, get the new expectation approved and update the example, code and tests together. A passing classifier prediction never overrides a rule.

The test suite reads the numbered examples directly. Keep IDs stable and add rows in order. The first eight also appear in [the CI sample](requirements-sample.txt). If one changes, check the matching input and expected positions in [the workflow](.github/workflows/ci.yml).
