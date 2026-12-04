# Spec 01: Data selection

| | |
|---|---|
| Status | implemented |
| Code | `src/text2sql/spider.py`, `src/text2sql/db.py`, `src/text2sql/selection.py` |
| Tests | `tests/test_spider.py`, `tests/test_db.py`, `tests/test_selection.py` |
| Analysis | `notebooks/01_data_selection.ipynb` |

## Goal

Build the English half of the benchmark: 200 Spider dev questions, 50 per difficulty level, picked by one fixed and repeatable procedure. Also set aside 20 pilot questions that the main experiment never uses.

## Input

| Item | Value |
|---|---|
| Dataset | Spider 1.0 dev set (Yu et al., EMNLP 2018) |
| Source | official link on https://yale-lily.github.io/spider |
| File | `spider_data.zip`, 205,800,266 bytes |
| SHA-256 | `00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b` |
| License | CC BY-SA 4.0 |
| Used from the zip | `dev.json`, `tables.json` and the 20 dev databases |

The zip is downloaded once into `data/raw/spider/`, which git ignores. The checksum is verified before anything is unpacked.

## Rules

1. **Population.** All 1,034 dev questions over 20 SQLite databases.
2. **Difficulty.** Each question gets the official Spider level (easy, medium, hard, extra). The rule is ported from the official `evaluation.py` and applied to the parsed query stored in `dev.json`. The counts must match the published dev figures: 248 easy, 446 medium, 174 hard, 166 extra.
3. **Gold check.** Every gold SQL query is run on its database through a read-only connection. A question whose gold query raises an error is not eligible, because it could never be scored. The number of rows returned is recorded. Questions with an empty gold result stay eligible and are flagged for later analysis.
4. **One question per query.** Spider often pairs two phrasings with the same gold SQL. Questions on the same database with the same gold SQL (ignoring case and spacing) count as duplicates, and only one of them can be selected. This gives 200 distinct SQL targets and keeps items independent for McNemar's test.
5. **Draw.** The 1,034 dev positions are shuffled once with Python's `random.Random(42)`. Questions are visited in that order. Per difficulty level, the first 50 eligible questions go to the test set and the next 5 go to the pilot set.
6. **Fixed order.** The 200 test questions are shuffled once more with the same random generator and get ids `T001` to `T200` in that order. Every experiment runs them in this order, which the Reflexion memory rule depends on. Draw order is not reused as run order: levels with few candidates fill up late in the draw, so hard and extra questions would bunch at the end. Pilot questions get `P01` to `P20` the same way.
7. **Seed.** The seed 42 was fixed before the first draw and is never changed because of what a draw looks like.
8. **No leakage.** This step makes no LLM calls. Gold SQL is used only for rules 2 to 4. Pilot and test questions never share a gold query.

## Output

All files live in `data/benchmark/` and are committed.

| File | Rows | Content |
|---|---|---|
| `spider_dev_pool.csv` | 1,034 | every dev question with its level, gold check, draw order and role |
| `test_en.csv` | 200 | the test set in run order |
| `pilot_en.csv` | 20 | the pilot set |
| `selection_manifest.json` | | source, checksum, seed and counts |

| Column | Meaning |
|---|---|
| `qid` | `T001` to `T200` for test, `P01` to `P20` for pilot, empty otherwise |
| `dev_index` | position of the question in Spider `dev.json`, starting at 0 |
| `db_id` | Spider database name |
| `difficulty` | easy, medium, hard or extra |
| `question` | original English question |
| `gold_sql` | reference SQL from Spider |
| `gold_rows` | number of rows the gold SQL returns |
| `gold_error` | SQLite error text, empty when the gold SQL ran (pool file only) |
| `draw_order` | position in the seeded shuffle, starting at 1 (pool file only) |
| `role` | test, pilot, unused, duplicate or ineligible (pool file only) |

## Acceptance checks

Each one is an automated test.

- Difficulty counts equal the published 248, 446, 174 and 166.
- The test set has 200 questions, 50 per level. The pilot set has 20, 5 per level.
- No selected question has a gold error.
- No two selected questions share a database and a gold query.
- Run order is mixed: every block of 50 test questions holds at least 5 of each level.
- Running the code again reproduces the committed files exactly.
- The read-only connection rejects every write.

## Decisions beyond the proposal

The proposal says only "we select 200 questions". These choices fill that gap and belong in the report.

- Rule 4, one question per gold query.
- The 20 question pilot set, used for prompt and cost checks so the test set stays untouched.
- Rule 3, questions with an empty gold result are kept, not filtered out.

## Out of scope

- Roman Urdu translation (spec 02).
- Choosing the 20 questions for the spelling test.
- Timeouts and statement guards for the SQL tool (spec 03).

## How to run

```powershell
conda activate ai-agents
python -m text2sql.selection
pytest
```
