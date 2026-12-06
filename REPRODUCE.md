# Reproduce this project

This guide takes a new computer from nothing to the exact results of the project. It needs no API key and costs nothing. The rules behind it are in [spec 13](specs/13_reproducibility.md).

## What "exact" means here

The experiment is a set of answers that a language model gave on fixed dates. A model does not give the same answer twice, so the answers themselves are stored in the repository: every run log, every judgement and every review sheet. They are the data of the project.

Everything else is computed from them: the benchmark files, every score, every table and every test. One command computes all of it again and checks that each file comes back **byte for byte** as it is stored.

## What you need

- Git, and about 1 GB of free disk space.
- Conda (Miniconda is enough), or plain Python 3.12.
- An internet connection for the first run. It downloads the Spider dataset once, about 200 MB, and checks it against a fixed checksum.

## Steps

Windows PowerShell is shown. On macOS and Linux the commands are the same, but the check was made on Windows only.

```powershell
git clone https://github.com/SafiUllahAdam/lost-in-translation.git
cd lost-in-translation
conda env create -f environment.yml
conda activate ai-agents
python -m text2sql.reproduce
pytest
```

| Step | What it does | Time |
|---|---|---|
| `git clone` | copies the code, the logs, the judgements and the results, about 10 MB | under a minute |
| `conda env create` | builds the environment `ai-agents` with Python 3.12.16, SQLite 3.54.1 and the pinned packages | a few minutes |
| `python -m text2sql.reproduce` | downloads Spider, rebuilds every derived file and compares it with the stored one | 5 minutes without the download, 20 minutes with it on a busy machine |
| `pytest` | runs the test suite, which also checks the stored results against the logs | about 2 minutes |

The reproduce command ends with one of two lines:

```
REPRODUCED: every rebuilt file equals the committed one, byte for byte.
NOT REPRODUCED: see the lines above. Changed files were put back.
```

It never leaves the folder changed: a file that comes out differently is reported and put back as it was.

Without conda, any Python 3.12 works:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

`requirements.lock.txt` lists all 129 packages the project needs, the indirect ones included, at the versions of the environment in which the experiments ran. It was written on Windows. Use it only when a newer indirect package breaks something:

```powershell
pip install -r requirements.lock.txt
pip install --no-deps -e .
```

## Optional: the notebooks

```powershell
python -m ipykernel install --user --name ai-agents --display-name "Python (ai-agents)"
python -m text2sql.reproduce --notebooks
```

The first command makes the kernel **Python (ai-agents)** known to VS Code and Jupyter, so the notebooks in `notebooks/` open with it. The second runs all notebooks from top to bottom, about ten minutes, and reports any that fail. Each notebook ends with its own table of checks. A figure may differ in a few bytes from the stored one, because fonts differ between machines. That is reported and is no failure.

## What is rebuilt and from what

| Command inside the check | Files it rebuilds | From |
|---|---|---|
| `python -m text2sql.selection` | `data/benchmark/test_en.csv`, `pilot_en.csv`, `spider_dev_pool.csv`, `selection_manifest.json` | the Spider download and the fixed seed |
| `python -m text2sql.translation` | `data/benchmark/test_ur.csv`, `pilot_ur.csv`, `translation_manifest.json` | the review sheets in `data/translation/` |
| `python -m text2sql.evaluation pilot` and `test`, also with `--name pilot_verified`, `test_verified`, `pilot_verified_opus`, `pilot_checked` | the six `*_scores.csv` files of these logs in `data/results/` | the run logs in `data/runs/` |
| `python -m text2sql.replay claude-opus-5-5 --name replay_opus` | `data/results/replay_opus_verdicts.csv` | `data/runs/replay_opus/verdicts.jsonl` |
| `python -m text2sql.analysis` | `data/results/failure_causes.csv` | the owner's labels in `data/analysis/failure_labels.csv` |
| `python -m text2sql.variants`, `python -m text2sql.evaluation variants` | `data/benchmark/variants_*.csv`, `data/results/variants_scores.csv` | the review sheet of the variants and the log `variants` |
| `python -m text2sql.shop` | the shop database, `data/demo/shop_en.csv`, `shop_ur.csv`, `data/results/shop_scores.csv` | `data/demo/shop_questions.csv` and the log `shop` |
| `python -m text2sql.semantic pilot` and `test` | `data/results/semantic_pilot.csv`, `semantic_test.csv` | the judgements and review sheets in `data/analysis/` |

The semantic step also builds the 220 packets of the judges again and stops if one differs from the stored packet.

## What is stored and not rebuilt

| Stored data | Why it cannot be made again |
|---|---|
| `data/runs/`: the run logs of the agent, with every raw answer of the model | paid model answers of fixed dates. The logs are the experiment |
| `data/analysis/semantic/`: packets, judgements and the API log of the judges | answers of the judge model |
| `data/translation/`, `data/analysis/*.csv`, `data/demo/shop_questions.csv` | human work: reviews, labels and validations. Drafts of a model are frozen beside them |
| `data/results/seeded_verdicts*.csv` | answers of the verifier to seeded statements |
| `Lost in Translation - MLTA 2026 Project Proposal.pdf` | the proposal, the source of truth |

The commands that made them are in the [README](README.md) and in the specs. They call the paid API and need a key. They skip every run that is already in a log, so on a full copy they send nothing. Do not delete a log to run one again: a new run gives new answers, not these.

## Moving to another computer

1. Follow the steps above on the new computer.
2. Only for paid commands or the chat page: copy `.env.example` to `.env` and put the API key in it. Carry the key by hand, never through git. The file `.env` is ignored by git.
3. Only to commit from the new computer: give git the same name and email as on the old one, so GitHub shows the same author.
4. Nothing else has to be copied. The Spider download and the shop database are built by the check. The working rules for Claude Code are in `CLAUDE.md`, and `AGENT_GUIDE.md` tells an agent how to set the project up, step by step.

## Folder map

```
lost-in-translation/
  REPRODUCE.md            this guide
  AGENT_GUIDE.md          the same steps for a coding agent
  README.md               the project, its final results and the main commands
  CLAUDE.md               working rules of the project
  environment.yml         the conda environment
  requirements.txt        the pinned packages
  requirements.lock.txt   every package, at the versions of the experiments
  .env.example            where the API key goes, without a key
  app.py                  the chat demo
  specs/                  one spec per step, written before the code
  src/text2sql/           all logic
  tests/                  the test suite
  notebooks/              one analysis notebook per step
  reports/figures/        figures saved by the notebooks
  data/
    benchmark/            the questions: 200 test, 20 pilot, 20 variants, in each language
    translation/          Roman Urdu drafts and the human review sheets
    runs/                 run logs, one folder per run
    results/              one row per run with its scores
    analysis/             labelled failures, the judgements and the review sheets of spec 12
    demo/                 the shop questions of the demo
    raw/                  the Spider download, not in git
```

## If something goes wrong

- **`conda` is not recognised, or `conda activate` does nothing.** Open the Anaconda PowerShell Prompt from the Start menu, or run `conda init powershell` once and open a new terminal.
- **The Spider download fails.** Download the Spider 1.0 zip by hand from the link on https://yale-lily.github.io/spider and save it as `data/raw/spider/spider_data.zip`. Run the check again. It accepts the file only when the checksum is right. After a broken download, delete that file first.
- **A file is reported as different.** Check `python --version` (3.12) and `python -c "import sqlite3; print(sqlite3.sqlite_version)"` (3.54.1). The conda environment pins both. Then open an issue with the lines the check printed.
- **A notebook asks for a kernel.** Run the `ipykernel install` command above.
