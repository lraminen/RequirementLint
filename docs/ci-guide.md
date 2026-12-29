# Checking requirements in CI

## A required check for your team

Use the built-in rules for the check that can block a change. Run from the RequirementLint checkout with [the dependencies installed](../README.md#try-the-sample). This example uses a Linux runner and a neighboring folder of Markdown files.

```sh
.venv/bin/python -m requirementlint --rules-only ../specs
```

Pass a Markdown directory, one or more files, or standard input. Directories include Markdown files by default; named files of any type are always linted. Use `--include` and `--exclude` globs when expanding directories. In `.md` files, paragraphs and list items are requirements; headings and code blocks are skipped, and wrapped lines in a unit are joined. `.txt` files stay one requirement per line.

### Reading source locations

Each finding prints once. Lines start at 1 and columns start at 0. The end column is exclusive. File locations use the original source positions, including any indentation and list markers.

| Matched text | Location format |
| --- | --- |
| On one line | `path:line:start:end:rule` |
| Across lines | `path:startLine:startColumn-endLine:endColumn:rule` |

For example, this two-line paragraph in `spec.md` produces `spec.md:1:24-2:8:RL001`.

```text
The service must remain highly
reliable during peak traffic.
```

The range starts at the `h` in `highly` and ends just after the `e` in `reliable`. Classifier-only findings cover the whole Markdown requirement, including any continuation lines. A requirement can wrap while its flagged word stays on one line. In that case the single-line format still applies.

### Checking the sample

Try the command on this repository's [sample spec tree](../samples/spec-repo).

```sh
.venv/bin/python -m requirementlint --rules-only samples/spec-repo
```

That command must exit `1` and print `RL001` on the wrapped `seamlessly` list item and `RL003` on `fast` in `performance/load.md`. The heading `High capacity` and the quoted labels stay clean.

### Interpreting results for your own specifications

| Exit | What CI should do | What the reviewer should do |
| --- | --- | --- |
| `0` | Pass | Still check the meaning and completeness of the requirements. |
| `1` | Block the change | Review the flagged wording or [report a false positive](../CONTRIBUTING.md#report-a-false-positive). |
| `2` | Fail the check | Fix the input path, encoding or tool setup and rerun. |

Let the command's exit status reach CI. Ignoring all failures would also hide setup errors.

## Optional classifier review

The default CLI runs the rules and the trained classifier together. A line marked `classifier` gets the same exit code as a rule finding. For example, the rules accept “Load the Fast preset.” because Fast names a preset. The classifier can still ask for review.

`--advisory` also runs both checks. It differs from `--rules-only` by loading the classifier and requiring a trained model. It differs from the default by labeling classifier-only findings and unfamiliar vocabulary as advisory: they print with the original line and offsets and exit `0`. Rule findings keep their IDs, locations and explanations and still exit `1`. `--advisory` cannot be combined with `--rules-only`.

The model learns from [synthetic examples](../data/README.md). Its results on those examples do not establish how often it will flag valid requirements in your project. Keep `--rules-only` as the required check until there is evidence to treat classifier advice as a mandatory finding.

- **Locally**, train with [the command in the README](../README.md#check-your-own-requirements), then run `--advisory` to see model suggestions without failing on them. The default CLI still exits `1` for a model-only warning. Either mode exits `2` if the model is missing. The Streamlit app can still run the rules.
- **On a fresh CI runner**, skip training for the required rules-only check. If you also want classifier advice, train in a separate job with `.venv/bin/python train_model.py` and run `--advisory`. Treat `2` as a failed run even in that optional job.
- **Keep generated files local.** The model and evaluation reports under `models/` are ignored by Git. Rebuild them from the project's training data and code when those change.

This example prints classifier-only advice without blocking, still blocks on rule findings, and still fails on a missing model, unreadable input or other tool error. Keep the required `--rules-only` check above in place.

```sh
set -e
.venv/bin/python train_model.py
.venv/bin/python -m requirementlint --advisory ../specs
```

| Exit | What this job does |
| --- | --- |
| `0` | Pass. Review any `classifier: advisory:` lines in the log. |
| `1` | Block. Rule findings and any advisories are in the log. |
| `2` | Fail. Fix the model, path, encoding or tool setup. |

## Why this repository expects warnings

[Our workflow](../.github/workflows/ci.yml) runs on pushes and pull requests. It trains a fresh model and runs unit tests on Python 3.12 and 3.15. A Python 3.15 job trains the model and runs the default CLI on [the line-based sample](../requirements-sample.txt). Another job runs `--rules-only` on [the Markdown spec tree](../samples/spec-repo).

The line-based sample tests whether the checker works. Lines 1–4 must produce exactly the expected rule IDs and positions, lines 5–8 must stay clear, and the command must exit `1`. The spec-tree job must print the wrapped `seamlessly` and `fast` warnings at the expected paths and columns. A missing warning, an extra warning or a classifier flag replacing a rule fails that test.
