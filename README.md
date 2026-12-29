# RequirementLint

RequirementLint checks English software requirements for wording that's hard to test. After installation, it runs offline on your computer. No API key or paid service is needed.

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
1:28:35:RL001: The required speed is not measurable from 'quickly' alone.
```

This first warning means rule `RL001` found `quickly` on line `1`. Counting from zero, the word starts at position `28` and ends just before `35`.

## Check your own requirements

**From a file** — Save one requirement per line in a UTF-8 text file. Replace `requirements-sample.txt` in the last command above with your file's path.

**In a browser** — Start the local app, open the address it prints, paste one requirement per line and click **Analyze**.

| Task | Windows (PowerShell) | macOS or Linux |
| --- | --- | --- |
| Start the app | `.\.venv\Scripts\python.exe -m streamlit run app.py` | `.venv/bin/python -m streamlit run app.py` |
| Train the optional model | `.\.venv\Scripts\python.exe train_model.py` | `.venv/bin/python train_model.py` |
| Run the tests | `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` | `.venv/bin/python -m unittest discover -s tests -v` |

The built-in rules flag vague wording, unclear quantities and missing time limits. They skip labels in paired double quotes, such as `"Quickly"` on a button. See [examples of all four rules](docs/examples.md).

### Optional local model

The model learns from [sample requirements](data/README.md) and can flag a whole line for review when the rules find no specific phrase. [How the model works and where it can go wrong](docs/model-notes.md).

Train it once, then remove `--rules-only` from the file command. The app uses the saved model automatically. Without a model, the app still runs the built-in rules.

## Command-line reference

| Exit code | Meaning |
| --- | --- |
| `0` | No findings |
| `1` | At least one line needs review |
| `2` | The check couldn't run, for example because the file or trained model was missing |

To read piped text, use `-` in place of the file path or omit the path. Both files and piped input use UTF-8. The tool ignores a leading byte order mark (BOM).

## GitHub Actions

On every push and pull request, [GitHub Actions](.github/workflows/ci.yml) runs the tests on Python 3.12 and 3.15. It also trains the model and checks the sample file on Python 3.15. That check requires exit code `1` and exactly four warnings with the expected rule IDs and positions.

## Thanks

Thanks to Vinit Kumar Gupta for creating [RequirementLint](https://github.com/VinitKumarGupta/RequirementLint). This independent copy adds the offline command-line tool and GitHub Actions checks.
