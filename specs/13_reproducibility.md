# Spec 13: Reproducibility

| | |
|---|---|
| Status | Check and guide written on 2026-12-06. The check passes on the working folder. The clean copy of rule 10 is still to be recorded. |
| Code | `src/text2sql/reproduce.py` |
| Tests | `tests/test_reproduce.py` |
| Guide | `REPRODUCE.md` |

## Goal

Anyone who copies the repository from GitHub gets the exact results of the project on a new computer, with one command, no API key and no cost. The owner asked for this on 2026-12-06, to move the project to another device.

## Why

A result that only exists on one computer cannot be checked. The project already stores every log and rebuilds its scores from them, but the steps were spread over twelve specs, the environment was assumed to exist, and nothing checked that a rebuild gives the stored files.

## What "exact" means

- **Stored, not made again.** The answers of the models, the judgements and the human review sheets are data. A model does not answer the same way twice, so a new run would be a new experiment. These files are committed and are never rebuilt.
- **Rebuilt and compared.** Every file that is computed from them is built again and must equal the stored file byte for byte: the benchmark files, the score files and the result files of every spec.

## Rules

1. **One command.** `python -m text2sql.reproduce` runs every command that rebuilds a file without the API, in the order of the specs, and then compares every file under `data/` with what it was before.
2. **Byte for byte.** A rebuilt data file must have the same bytes. `.gitattributes` already stores data files with one kind of line ending on every machine, so the comparison holds across systems.
3. **Nothing is left changed.** A file that comes out differently is reported and put back. A new file or a missing file is reported. The command ends with exit code 1 unless everything is equal.
4. **No money.** The check gives every step a key that opens nothing, so no step can send a paid request, whatever it does. No step asks for a paid run.
5. **Pinned environment.** `environment.yml` pins Python 3.12.16 and SQLite 3.54.1, the versions of the experiments, and installs `requirements.txt`, which pins the packages the project imports. `requirements.lock.txt` lists every package of the install that was checked, the indirect ones included.
6. **No heavy files.** The Spider download (about 200 MB) and the shop database stay out of git. The check downloads Spider once, verifies its checksum and builds the database. The largest committed file is a run log of 2.9 MB.
7. **Speed of the machine must not matter.** A logged statement that is run again offline gets a limit of 120 seconds (`REPLAY_TIMEOUT_S`), in the scoring of spec 05 and in the semantic evaluation of spec 12. The limit of the agent's tool stays 10 seconds. No logged attempt of any run hit that limit, so no score changes.
8. **Notebooks.** `python -m text2sql.reproduce --notebooks` also runs every notebook from top to bottom, in memory. The stored notebooks are not rewritten. A figure may differ in bytes between machines, since fonts do. That is reported and is no failure.
9. **Secrets do not travel.** `.env.example` shows where the key goes. The key itself is carried by hand and never committed.
10. **Checked on a clean copy.** The guide counts as done only after a fresh copy of the repository, in a fresh environment, has passed the check, the tests and the notebooks.

## Output

`src/text2sql/reproduce.py`

| Name | Does |
|---|---|
| `STEPS` | the commands of the check, each with the files it stands for |
| `snapshot(folders)` | the bytes and the change time of every file, without the downloads and the built databases |
| `rebuild(steps)` | runs the steps, compares every file with its snapshot and puts changed files back |
| `run_notebooks()` | executes every notebook in memory and names those that fail |

| File | Content |
|---|---|
| `REPRODUCE.md` | the guide: steps, what is rebuilt from what, what is stored, moving to another computer |
| `environment.yml` | the conda environment `ai-agents` |
| `requirements.lock.txt` | every package of the checked install |
| `.env.example` | the place of the API key, without a key |

## Acceptance checks

- The check passes on the working folder: every rebuilt file is identical.
- The tests of the check pass: an identical rebuild, a changed file that is put back, a new and a missing file, a failing step, and the key that opens nothing.
- The full test suite passes.
- A fresh copy in a fresh environment passes the check, the tests and the notebooks (rule 10).

## Record

**Working folder, 2026-12-06.** `python -m text2sql.reproduce --notebooks` ended with `REPRODUCED`: 735 files checked, 36 rebuilt and identical (24 by the 16 steps, 12 more by the notebooks), 699 not rebuilt, no figure drawn differently, 12 of 12 notebooks ran. The steps took under 5 minutes. The full test suite passes with 131 tests.

**What the first run found.** The first run of the check reported `data/results/semantic_test.csv` as different, in 20 run rows. The rows that were looked at belong to T062 on the database `wta_1`. Its heaviest statement takes 4.4 seconds alone on this machine. The file on disk had been rebuilt earlier that day, after the owner's acceptance of the sample of spec 12, while the machine was busy. A statement then passed the limit of 10 seconds, lost its result, and the runs were tied to other results without a word. That file was never committed. The file of commit `f472105` on GitHub was right: after the fix a rebuild equals it in every column but `owner_verdict`, with 1,683 runs right by execution and 1,922 by meaning, as published. Rule 7 and the checked run mapping come from this finding.

**Clean copy (rule 10).** Not recorded yet.

## Decisions

- **The check runs the real commands.** It starts the same commands a reader would type, one by one, and looks at the files afterwards. So the guide and the check cannot drift apart.
- **Before and after, not a list of checksums.** The stored files are their own reference. A second list of checksums would be one more thing to keep right.
- **A longer limit for replays (rule 7).** This touches the scoring code of spec 05 in one argument. The match rule is unchanged. It was needed: the check found that the heaviest question, T062 on the database `wta_1`, could pass the 10 seconds on a busy or slower machine and then fall out of the results.
- **The run mapping is checked.** `semantic_scores` now takes its candidates through `packets`, which stops when they differ from the stored packets. Before, a statement that timed out there could tie a run to the wrong result without a word.
- **No notebook for this spec.** The command prints its own report, and a notebook that runs the check would run inside the check.

## Known limits

- The paid runs cannot be reproduced, by their nature. What is reproduced is everything computed from their logs.
- The clean copy was checked on Windows. The commands are the same on macOS and Linux, but that was not tried.
- The download link of Spider may move one day. The guide says how to place the file by hand, and the checksum still guards it.
- `requirements.lock.txt` was written on Windows and names a few packages that only exist there.
- Figures are not compared strictly, because the same plot can differ in bytes between machines.

## How to run

```powershell
python -m text2sql.reproduce
python -m text2sql.reproduce --notebooks
pytest tests/test_reproduce.py
```

None of these commands calls an API.
