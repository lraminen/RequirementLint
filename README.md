# RequirementLint

Offline CI pre-lint for English software requirements.

It flags vague wording, imprecise quantities, and missing time limits. Checks use deterministic rules plus an optional local classifier. The classifier is not an LLM.

A finding is a reason to review a line. No finding does not mean the requirement is complete.

See [example requirements](docs/examples.md).

## Python

Python 3.12 to 3.15.

## Install

From the repository root:

```sh
python -m venv .venv
```

Windows:

```sh
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

macOS or Linux:

```sh
.venv/bin/python -m pip install -r requirements.txt
```

Commands below use `python`. Point them at the venv interpreter if it is not activated. No extra spaCy model download is needed. After install, the tool runs offline.

On Windows, use a standard CPython install, not MSYS2 Python, so spaCy's wheels install.

## Streamlit app

```sh
python -m streamlit run app.py
```

Open the local URL if the browser does not. Paste one English requirement per line and select **Analyze**.

The app still runs without a trained model. Rules still apply. Run `python train_model.py` if you want classifier predictions too.

## CLI

One English requirement per line. Train first unless you pass `--rules-only`.

```sh
python train_model.py
python -m requirementlint requirements-sample.txt
```

Exit codes:

- `0` — no findings
- `1` — at least one finding
- `2` — tool or setup error (missing file, missing model, or import failure)

Each finding prints the rule id, character offsets in the original line, and the explanation. The CLI does not rewrite requirements.

### Rules only

Skip the classifier. No trained model is required.

```sh
python -m requirementlint --rules-only requirements-sample.txt
```

### Stdin and encoding

Pass `-` for stdin, or omit the path. Files and stdin are read as UTF-8. A leading BOM is stripped (`utf-8-sig`).

```sh
python -m requirementlint --rules-only - < requirements-sample.txt
```

### Quoted labels

Text inside paired straight or curly double quotes is treated as a label and is not flagged. Example: `"Quickly"` on a button. Single quotes, escaped quotes, and nested quotes are not special.

## GitHub Actions

`.github/workflows/ci.yml` runs on push and pull request.

- Unit tests on Python 3.12 and 3.15: install, train, then `python -m unittest discover -s tests -v`
- Lint job on Python 3.15: train, then `python -m requirementlint requirements-sample.txt`

`requirements-sample.txt` is a failing fixture. The first four lines should flag. The last four should not. The lint job succeeds on exit `1` with those four findings. Exit `0` or `2` fails that job.

## Tests

```sh
python -m unittest discover -s tests -v
```

## Thanks

Thanks to Vinit Kumar Gupta for the original RequirementLint. This copy exists so we can push CI, Python 3.12–3.15 pins, and the offline CLI and GitHub Actions work to an independent GitHub repo, without changing the original project.

https://github.com/VinitKumarGupta/RequirementLint
