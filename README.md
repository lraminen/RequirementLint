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

**From text files** — Save one requirement per line in UTF-8. Replace `requirements-sample.txt` in the sample command with one or more file paths.

**From Markdown** — Pass a file or folder. The CLI checks paragraphs and list items, joins wrapped lines and skips headings and code blocks. A folder scan includes `.md` and `.markdown` files in subfolders by default. Try the [sample folder](samples/spec-repo) first.

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\python.exe -m requirementlint --rules-only samples/spec-repo
```

**macOS or Linux**

```sh
.venv/bin/python -m requirementlint --rules-only samples/spec-repo
```

**Expect two warnings and exit code `1`.** The heading `High capacity`, quoted labels and code examples should stay clear.

```text
samples/spec-repo/features/lists.md:5:2:12:RL001: 'Seamlessly' does not identify the user-visible behavior or acceptance threshold.
samples/spec-repo/performance/load.md:4:0:4:RL003: 'fast' does not specify a measurable upper limit for loading time.
```

The second warning points to `fast` on line 4, columns 0 through 3, even though `load` is on the previous line.

When the flagged phrase itself wraps, the warning shows both endpoints. For example, `spec.md:1:24-2:8:RL001` covers `highly` starting at column 24 on line 1 and `reliable` ending just before column 8 on line 2. [See the two-line example](docs/ci-guide.md#reading-source-locations).

**In a browser** — Start the local app, open the address it prints, paste one requirement per line and click **Analyze**.

| Task | Windows (PowerShell) | macOS or Linux |
| --- | --- | --- |
| Start the app | `.\.venv\Scripts\python.exe -m streamlit run app.py` | `.venv/bin/python -m streamlit run app.py` |
| Train the optional model | `.\.venv\Scripts\python.exe train_model.py` | `.venv/bin/python train_model.py` |
| Run the tests | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` | `.venv/bin/python -m unittest discover -s tests -v` |

The built-in rules flag vague wording, unclear quantities and missing time limits. They skip labels in paired double quotes, such as `"Quickly"` on a button. See [examples of all four rules](docs/examples.md).

### Optional local model

The model learns from [sample requirements](data/README.md). It can flag a whole requirement for review, including multiple Markdown lines, without identifying a specific phrase. [How the model works and where it can go wrong](docs/model-notes.md).

Train it once, then replace `--rules-only` with `--advisory` to see model suggestions without blocking a build on them. Omit both flags to make model warnings count as findings too. Both modes require a trained model. The app uses a saved model when available and otherwise runs the built-in rules.

## Command-line reference

| Exit code | Meaning |
| --- | --- |
| `0` | No findings. With `--advisory`, classifier-only advice also exits `0`. |
| `1` | At least one line needs review. With `--advisory`, only rule findings exit `1`. |
| `2` | The check couldn't run, for example because the file or trained model was missing |

- To pipe text into the CLI, use `-` or omit the path. Use one requirement per line. Files and piped input use UTF-8 and may start with a byte order mark (BOM).
- For folder scans, `--include` replaces the default Markdown patterns and `--exclude` skips matches. Repeat either option for more patterns. Explicit file paths are always checked.
- Choose either `--advisory` or `--rules-only` when using a mode flag.

## Which checks should block a build?

**For your own requirements, use `--rules-only` as the required CI check.** Pass on `0`, block on findings (`1`) and fail on tool errors (`2`). Use `--advisory` when you want classifier suggestions in the log without treating them as a blocking finding. [CI and model setup](docs/ci-guide.md) explains why.

This repository's [GitHub Actions workflow](.github/workflows/ci.yml) tests the checker itself. It expects four warnings from the deliberately vague line-based sample, and the two warnings above from the Markdown spec tree, so exit `1` is correct for those jobs.

This example assumes the job runs from the RequirementLint checkout with dependencies installed and your requirements in `specs/`.

```yaml
- name: Lint specification Markdown
  run: python -m requirementlint --rules-only specs/
```

## Contributing

See [how to propose a rule or report a false positive](CONTRIBUTING.md).

## Thanks

Thanks to Vinit Kumar Gupta for creating [RequirementLint](https://github.com/VinitKumarGupta/RequirementLint). This independent copy adds the offline command-line tool and GitHub Actions checks.
