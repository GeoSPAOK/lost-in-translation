# Lost in Translation

Does self-correction close the low-resource language gap in Text-to-SQL LLM agents?

A study of English against Roman Urdu on the Spider benchmark, with an agent that writes SQL, runs it and repairs its own errors. The full plan is in `Lost in Translation - MLTA 2026 Project Proposal.pdf`.

## Progress

| Spec | Step | State |
|---|---|---|
| [01](specs/01_data_selection.md) | Data selection: 200 test and 20 pilot questions | done |
| [02](specs/02_translation.md) | Roman Urdu translation: 220 drafts, then human review | done |
| [03](specs/03_sql_tool.md) | Read-only SQL tool with guards and limits | done |
| 04 | Agent with three modes | planned |
| 05 | Evaluation | planned |

## Layout

| Path | Content |
|---|---|
| `specs/` | one spec per step, written before the code |
| `src/text2sql/` | all logic, imported by tests and notebooks |
| `tests/` | pytest suite |
| `notebooks/` | one analysis notebook per spec |
| `data/benchmark/` | frozen benchmark files, committed |
| `data/translation/` | Roman Urdu drafts and the human review sheets, committed |
| `data/raw/` | downloaded datasets, ignored by git |
| `reports/figures/` | figures saved by the notebooks |

## Setup

```powershell
conda activate ai-agents
pip install -r requirements.txt
```

Steps that call the Claude API read `ANTHROPIC_API_KEY` from a `.env` file in this folder. The file is ignored by git. Specs 01 to 03 need no key.

## Reproduce

```powershell
python -m text2sql.selection
python -m text2sql.translation
pytest
```

The first command downloads Spider (about 200 MB) on its first run, then rebuilds the English files in `data/benchmark/`. The second reports how far the Roman Urdu review is and does its next step. It never overwrites a review sheet. The tests confirm that rebuilt files equal the committed ones.

To read the analysis, open a notebook in `notebooks/` in VS Code and pick the kernel **Python (ai-agents)**.

## Roman Urdu review

1. Open `data/translation/review_owner.csv` in Excel. Correct `final_ur` where the Roman Urdu is wrong or unnatural, and type `yes` in `reviewed` for every row. Save as CSV.
2. Run `python -m text2sql.translation`. It writes `pilot_ur.csv` and creates `review_second.csv` with 52 sampled questions.
3. The second speaker fills `meaning_ok` and `natural` with `yes` or `no`.
4. Run the command again. It writes `test_ur.csv` and `translation_manifest.json`.

Quoted text, numbers and names must stay exactly as in the English. The command lists every row that breaks this.

## Data and license

The benchmark is built from the Spider dev set (Yu et al., EMNLP 2018), which is distributed under CC BY-SA 4.0. The files in `data/benchmark/` are derived from it, so the same license applies to them.
