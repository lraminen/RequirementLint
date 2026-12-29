# RequirementLint

RequirementLint is a command-line tool for checking English software requirements locally and in continuous integration (CI). It flags wording that's hard to test. After installation, it runs offline without an API key or paid service.

**Start with the rules-only command below.** It needs no trained model. The optional Streamlit app lets you paste requirements into a browser and review highlighted phrases.

> **Original** — The application should load **quickly**.
>
> **What needs review?** How long can loading take? How many people are using the app?
>
> **One possible revision** — The application must load within 2 seconds with 100 users connected at once.

RequirementLint flags **quickly** and suggests adding a time limit and test conditions. You choose the targets. A clean result doesn't guarantee that a requirement is complete.

## Try the sample

Use Python 3.12–3.15. Open a terminal in the folder containing `requirements.txt`. These commands install the tool and check a sample file using only the built-in rules.

**Windows (PowerShell)**

Use standard Python for Windows so the dependencies install correctly.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m requirementlint --rules-only requirements-sample.txt
```

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m requirementlint --rules-only requirements-sample.txt
```

**Expect four warnings and exit code `1`.** The first four lines of the [sample file](requirements-sample.txt) are deliberately vague. The last four should pass.

```text
requirements-sample.txt:1:28:35:RL001: The required speed is not measurable from 'quickly' alone.
```

This first warning means rule `RL001` found `quickly` on line `1` of `requirements-sample.txt`. Counting from zero, the word starts at position `28` and ends just before `35`. Piped stdin omits the path and prints `line:start:end:rule`.

## Check your own requirements

**From a file** — Save one requirement per line in a UTF-8 text file. Replace `requirements-sample.txt` in the last command above with your file's path.

**From a specification directory** — Pass a folder of Markdown files. Directories include `**/*.md` and `**/*.markdown` by default. Named files of any type are always linted. Use `--include` and `--exclude` to replace or skip globs. Stdin and `.txt` files stay one requirement per line.

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\python.exe -m requirementlint --rules-only samples/spec-repo
```

**macOS or Linux**

```sh
.venv/bin/python -m requirementlint --rules-only samples/spec-repo
```

**Expect two warnings and exit code `1`.** The [sample specification tree](samples/spec-repo) has clean pages, a heading named `High capacity` that is not a requirement, quoted labels, and a fenced example that must stay silent. It also has a wrapped `load fast` requirement and a wrapped list item.

```text
samples/spec-repo/features/lists.md:5:2:12:RL001: 'Seamlessly' does not identify the user-visible behavior or acceptance threshold.
samples/spec-repo/performance/load.md:4:0:4:RL003: 'fast' does not specify a measurable upper limit for loading time.
```

The second line means rule `RL003` found `fast` in `samples/spec-repo/performance/load.md` on line `4`, columns `0`–`4`, even though `load` was on the previous line of the same requirement.

**In a browser** — Start the local app, open the address it prints, paste one requirement per line and click **Analyze**.

| Task | Windows (PowerShell) | macOS or Linux |
| --- | --- | --- |
| Start the app | `.\.venv\Scripts\python.exe -m streamlit run app.py` | `.venv/bin/python -m streamlit run app.py` |
| Train the optional model | `.\.venv\Scripts\python.exe train_model.py` | `.venv/bin/python train_model.py` |
| Run the tests | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` | `.venv/bin/python -m unittest discover -s tests -v` |

The built-in rules flag vague wording, unclear quantities and missing time limits. They skip labels in paired double quotes, such as `"Quickly"` on a button. See [examples of all four rules](docs/examples.md).

### Optional local model

The model learns from [sample requirements](data/README.md) and can flag a whole line for review when the rules find no specific phrase. [How the model works and where it can go wrong](docs/model-notes.md).

Train it once, then remove `--rules-only` from the file command. The default CLI requires a trained model and returns `1` for either a rule finding or a model-only warning. `--advisory` runs the same checks but labels classifier-only findings as non-blocking advice. The app uses a saved model when available and otherwise runs the built-in rules.

## Command-line reference

| Exit code | Meaning |
| --- | --- |
| `0` | No findings. With `--advisory`, classifier-only advice also exits `0`. |
| `1` | At least one line needs review. With `--advisory`, only rule findings exit `1`. |
| `2` | The check couldn't run, for example because the file or trained model was missing |

To read piped text, use `-` in place of the file path or omit the path. Both files and piped input use UTF-8. The tool ignores a leading byte order mark (BOM). Repeat `--include` and `--exclude` to control directory expansion. `--include` replaces the default Markdown globs. `--advisory` cannot be combined with `--rules-only`.

## Which checks should block a build?

**For your own requirements, use `--rules-only` as the required CI check.** Pass on `0`, block on findings (`1`) and fail on tool errors (`2`). Use `--advisory` when you want classifier suggestions in the log without treating them as a blocking finding. [CI and model setup](docs/ci-guide.md) explains why.

This repository's [GitHub Actions workflow](.github/workflows/ci.yml) tests the checker itself. It expects four warnings from the deliberately vague line-based sample, and the two warnings above from the Markdown spec tree, so exit `1` is correct for those jobs.

To lint your own spec files in CI, install the dependencies, then let the command's exit status reach the job:

```yaml
- name: Lint specification Markdown
  run: python -m requirementlint --rules-only specs/
```

Pass on `0`, block on `1`, and fail the job on `2`. Each warning starts with `path:line:start:end:rule` so reviewers can open the file and select that span. [CI setup](docs/ci-guide.md) has a full example.

## Contributing

See [how to propose a rule or report a false positive](CONTRIBUTING.md).

## Thanks

Thanks to Vinit Kumar Gupta for creating [RequirementLint](https://github.com/VinitKumarGupta/RequirementLint). This independent copy adds the offline command-line tool and GitHub Actions checks.
