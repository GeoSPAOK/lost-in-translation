# Lost in Translation

Does self-correction close the low-resource language gap in Text-to-SQL LLM agents?

A study of English against Roman Urdu on the Spider benchmark, with an agent that writes SQL, runs it and repairs its own errors. The full plan is in `Lost in Translation - MLTA 2026 Project Proposal.pdf`.

## Progress

| Spec | Step | State |
|---|---|---|
| [01](specs/01_data_selection.md) | Data selection: 200 test and 20 pilot questions | done |
| 02 | Roman Urdu translation | planned |
| 03 | Read-only SQL tool | planned |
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
| `data/raw/` | downloaded datasets, ignored by git |
| `reports/figures/` | figures saved by the notebooks |

## Setup

```powershell
conda activate ai-agents
pip install -r requirements.txt
```

Steps that call the Claude API read `ANTHROPIC_API_KEY` from a `.env` file in this folder. The file is ignored by git. Spec 01 needs no key.

## Reproduce

```powershell
python -m text2sql.selection
pytest
```

The first command downloads Spider (about 200 MB) on its first run, then rebuilds `data/benchmark/`. The tests confirm that the rebuilt files equal the committed ones.

To read the analysis, open `notebooks/01_data_selection.ipynb` in VS Code and pick the kernel **Python (ai-agents)**.

## Data and license

The benchmark is built from the Spider dev set (Yu et al., EMNLP 2018), which is distributed under CC BY-SA 4.0. The files in `data/benchmark/` are derived from it, so the same license applies to them.
