# Checking requirements in CI

## A required check for your team

Use the built-in rules for the check that can block a change. Run from the RequirementLint checkout with [the dependencies installed](../README.md#try-the-sample). This example uses a Linux runner and a file in a neighboring checkout.

```sh
.venv/bin/python -m requirementlint --rules-only ../specs
```

Pass a Markdown directory, one or more files, or standard input. Directories include Markdown files by default; named files of any type are always linted. Use `--include` and `--exclude` globs when expanding directories. In `.md` files, paragraphs and list items are requirements; headings and code blocks are skipped, and wrapped lines in a unit are joined. `.txt` files stay one requirement per line.

Each warning is `path:line:start:end:rule: explanation`. Open that path, go to the line, and select the columns. A phrase split across a wrap still points at the original location of the flagged text.

This repository's [sample spec tree](../samples/spec-repo) is the checked example:

```sh
.venv/bin/python -m requirementlint --rules-only samples/spec-repo
```

That command must exit `1` and print `RL001` on the wrapped `seamlessly` list item and `RL003` on `fast` in `performance/load.md`. The heading `High capacity` and the quoted labels stay clean.

| Exit | What CI should do | What the reviewer should do |
| --- | --- | --- |
| `0` | Pass | Still check the meaning and completeness of the requirements. |
| `1` | Block the change | Review the flagged wording or [report a false positive](../CONTRIBUTING.md#report-a-false-positive). |
| `2` | Fail the check | Fix the input path, encoding or tool setup and rerun. |

Let the command's exit status reach CI. Ignoring all failures would also hide setup errors.

## Optional classifier review

The default CLI runs the rules and the trained classifier together. A line marked `classifier` gets the same exit code as a rule finding. For example, the rules accept “Load the Fast preset.” because Fast names a preset. The classifier can still ask for review.

The model learns from [synthetic examples](../data/README.md). Its results on those examples do not establish how often it will flag valid requirements in your project. Keep this review separate from the required check.

- **Locally**, train with [the command in the README](../README.md#check-your-own-requirements), then run the file check without `--rules-only`. The default CLI exits `2` if the model is missing. The Streamlit app can still run the rules.
- **On a fresh CI runner**, skip training for the required rules-only check. If you also want a model report, train in that separate job with `.venv/bin/python train_model.py` before running the default CLI. Keep the report visible for review. Treat `2` as a failed run even in an optional job.
- **Keep generated files local.** The model and evaluation reports under `models/` are ignored by Git. Rebuild them from the project's training data and code when those change.

For example, run this optional report in a separate job after installing dependencies. Keep the required rules-only check above in place because this report accepts exit `1` from either source.

```sh
set -e
.venv/bin/python train_model.py
status=0
.venv/bin/python -m requirementlint ../specs/requirements.txt || status=$?
if [ "$status" -gt 1 ]; then
    exit "$status"
fi
```

[Advisory mode is proposed in #33](https://github.com/lraminen/RequirementLint/issues/33). Today there is no single CLI mode that prints classifier warnings while letting only rule findings block the build.

## Why this repository expects warnings

[Our workflow](../.github/workflows/ci.yml) runs on pushes and pull requests. It trains a fresh model and runs unit tests on Python 3.12 and 3.15. A Python 3.15 job trains the model and runs the default CLI on [the line-based sample](../requirements-sample.txt). Another job runs `--rules-only` on [the Markdown spec tree](../samples/spec-repo).

The line-based sample tests whether the checker works. Lines 1–4 must produce exactly the expected rule IDs and positions, lines 5–8 must stay clear, and the command must exit `1`. The spec-tree job must print the wrapped `seamlessly` and `fast` warnings at the expected paths and columns. A missing warning, an extra warning or a classifier flag replacing a rule fails that test.
