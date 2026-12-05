# Lost in Translation

Does self-correction close the low-resource language gap in Text-to-SQL LLM agents?

A study of English against Roman Urdu on the Spider benchmark, with an agent that writes SQL, runs it and repairs its own errors. The full plan is in `Lost in Translation - MLTA 2026 Project Proposal.pdf`.

## Progress

| Spec | Step | State |
|---|---|---|
| [01](specs/01_data_selection.md) | Data selection: 200 test and 20 pilot questions | done |
| [02](specs/02_translation.md) | Roman Urdu translation: 220 drafts, then human review | done |
| [03](specs/03_sql_tool.md) | Read-only SQL tool with guards and limits | done |
| [04](specs/04_agent.md) | Agent with three modes, pilot and the 1,200 test runs | done |
| [05](specs/05_evaluation.md) | Evaluation: execution accuracy, language gap, McNemar tests | done |
| [06](specs/06_verifier.md) | Follow-up: an LLM verifier as a second reason to retry, 800 more test runs | done |

## Layout

| Path | Content |
|---|---|
| `specs/` | one spec per step, written before the code |
| `src/text2sql/` | all logic, imported by tests and notebooks |
| `tests/` | pytest suite |
| `notebooks/` | one analysis notebook per spec |
| `data/benchmark/` | frozen benchmark files, committed |
| `data/translation/` | Roman Urdu drafts and the human review sheets, committed |
| `data/runs/` | run logs of the agent, one folder per run, committed |
| `data/results/` | scores of the runs, one row per run, committed |
| `data/raw/` | downloaded datasets, ignored by git |
| `reports/figures/` | figures saved by the notebooks |

## Setup

```powershell
conda activate ai-agents
pip install -r requirements.txt
```

Steps that call the Claude API read `ANTHROPIC_API_KEY` from a `.env` file in this folder. The file is ignored by git. Only `python -m text2sql.agent` needs the key. The tests and the notebooks run without it.

## Reproduce

```powershell
python -m text2sql.selection
python -m text2sql.translation
pytest
```

The first command downloads Spider (about 200 MB) on its first run, then rebuilds the English files in `data/benchmark/`. The second reports how far the Roman Urdu review is and does its next step. It never overwrites a review sheet. The tests confirm that rebuilt files equal the committed ones.

To read the analysis, open a notebook in `notebooks/` in VS Code and pick the kernel **Python (ai-agents)**.

## Run the agent

```powershell
python -m text2sql.agent pilot
```

This calls the paid Claude API. It runs the 20 pilot questions in both languages and all three modes, and appends every run to `data/runs/pilot/runs.jsonl`. Three safety rules are built in:

- It stops at 5 USD unless `--budget` gives another limit.
- It skips every run that is already in the log, so a stopped run continues where it ended.
- It refuses a log that was made with another prompt. Use `--name` for a new folder.

`python -m text2sql.agent test` made the 1,200 runs of the experiment on 2026-12-04, for 5.20 USD. They are saved in `data/runs/test/runs.jsonl`. The command skips finished runs, so running it again sends nothing.

With `--verifier` the same two commands run the two verifier modes of spec 06 and write to `data/runs/pilot_verified/` and `data/runs/test_verified/`. That test run is done too: 800 runs on 2026-12-05, for 7.47 USD.

## Score the runs

```powershell
python -m text2sql.evaluation test
```

This compares the final SQL of every test run with the gold SQL and writes `data/results/test_scores.csv`. It calls no API. The result:

| Mode | English | Roman Urdu | Gap |
|---|---|---|---|
| single attempt | 86.5 % | 86.0 % | 0.5 points |
| self-correction | 85.0 % | 82.5 % | 2.5 points |
| self-correction with memory | 83.5 % | 82.0 % | 1.5 points |

No gap is statistically significant, and retry and memory did not raise accuracy. The reasons and the limits are in [notebook 05](notebooks/05_evaluation.ipynb).

## Verifier follow-up

In the first experiment the agent retried only after an SQL error or an empty result. A statement that ran and returned the wrong rows was never questioned. [Spec 06](specs/06_verifier.md) adds two modes with a verifier: a second request to the same model reads the question, the schema, the SQL and its rows, and accepts the answer or sends an objection back. It never sees the gold SQL.

```powershell
python -m text2sql.evaluation test --name test_verified
```

This scores the 800 runs of the two new modes and writes `data/results/test_verified_scores.csv`. It calls no API. The result:

| Mode | English | Roman Urdu | Gap |
|---|---|---|---|
| self-correction with a verifier | 86.5 % | 83.0 % | 3.5 points |
| the same with memory | 83.5 % | 83.0 % | 0.5 points |

The verifier accepted 784 of 794 statements. It fixed one question, broke none and doubled the cost of a run. Accuracy and the language gap did not change in a way that holds after the correction for twelve planned tests. The details and the limits are in [notebook 06](notebooks/06_verifier.ipynb).

## Roman Urdu review

1. Open `data/translation/review_owner.csv` in Excel. Correct `final_ur` where the Roman Urdu is wrong or unnatural, and type `yes` in `reviewed` for every row. Save as CSV.
2. Run `python -m text2sql.translation`. It writes `pilot_ur.csv` and creates `review_second.csv` with 52 sampled questions.
3. The second speaker fills `meaning_ok` and `natural` with `yes` or `no`.
4. Run the command again. It writes `test_ur.csv` and `translation_manifest.json`.

Quoted text, numbers and names must stay exactly as in the English. The command lists every row that breaks this.

## Data and license

The benchmark is built from the Spider dev set (Yu et al., EMNLP 2018), which is distributed under CC BY-SA 4.0. The files in `data/benchmark/` are derived from it, so the same license applies to them.
