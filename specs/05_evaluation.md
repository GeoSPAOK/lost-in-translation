# Spec 05: Evaluation

| | |
|---|---|
| Status | implemented |
| Code | `src/text2sql/evaluation.py` |
| Tests | `tests/test_evaluation.py` |
| Analysis | `notebooks/05_evaluation.ipynb` |

## Goal

Score the 1,200 test runs of spec 04 and answer the research question with numbers: how large is the gap between English and Roman Urdu in each mode, how much do retry and memory gain, and does the gap get smaller. Scoring reads the saved run logs and the databases. It calls no model and costs nothing.

## Input

| Item | Value |
|---|---|
| Run logs | `data/runs/test/runs.jsonl` for the experiment, the pilot logs for building the scorer |
| Gold SQL | column `gold_sql` of `test_en.csv` and `pilot_en.csv` |
| Databases | the 20 Spider dev databases in `data/raw/spider/database/` |
| SQL tool | `run_query` of spec 03, for the gold statement and for every statement of the agent |

## Rules

1. **What is scored.** The final statement of a run is its answer. Every earlier attempt is scored too, so the first attempt of each run is known.
2. **Gold result.** The gold SQL runs on the same database through the same tool. If a gold statement does not run, scoring stops with an error.
3. **Match rule.** An answer is right when it returns the gold result. This is the execution match of the official Spider evaluation script:
   - two empty results match,
   - the number of rows and the number of columns must be equal,
   - the rows must be the same, repeated rows counted,
   - the columns may come in any order,
   - the order of the rows counts only when the gold SQL has an `ORDER BY`.

   Values are compared as SQLite returns them. Nothing is rounded and no letter case is changed.
4. **Wrong by rule.** A run is wrong when it has no statement, or when its statement fails, is blocked, runs out of time or is cut at the row limit.
5. **Statements run as written.** Unlike the default of the official script, `DISTINCT` is not removed from the statements before they run.
6. **Execution accuracy.** Right runs divided by all runs, for each language and mode, with a 95 percent Wilson interval.
7. **Language gap.** English accuracy minus Roman Urdu accuracy, in each mode.
8. **Self-correction gain.** Accuracy of a later mode minus accuracy of an earlier mode, in each language: `correction` minus `single`, `reflexion` minus `single`, `reflexion` minus `correction`. Also the share of wrong first attempts that end right, and the number of right first attempts that end wrong.
9. **Gap change.** The gap in `single` minus the gap in `correction`, and the same for `reflexion`. A positive number means the gap got smaller.
10. **Tests.** Every comparison is paired on the same 200 questions and tested with McNemar's exact test, two-sided. Eleven tests are planned: 3 language gaps, 6 mode gains and 2 gap changes. A result is significant at p < 0.05. Because eleven tests are run, the Holm correction is reported next to each p value, and a result counts as robust only when it stays below 0.05 after the correction.
11. **Secondary metrics.** Valid SQL rate (the final statement ran), attempts, input and output tokens, seconds and cost per run, for each condition and each difficulty level. Tokens and cost cover every request of a run, the lesson request included. Seconds cover the time until the final answer: model time plus SQL time of the attempts.
12. **Noise check.** The first attempt of `single` and of `correction` is the same request. Their first attempts are compared with the same test. Any difference there is run-to-run noise, and it shows how large a difference can be without any real cause. It is not one of the eleven tests.
13. **Order of work.** The scorer is written and tested on the pilot logs. These rules were fixed before the test log was scored for the first time.
14. **Replay check.** Scoring runs every logged statement again. Each one must return the same status and the same number of rows as in the log.

## Output

Functions in `src/text2sql/evaluation.py`.

| Function | Does |
|---|---|
| `same_result(expected, got, ordered)` | the match rule for two results |
| `score_runs(split, name)` | scores every run of a log and returns one row per run |
| `accuracy(scores, by)` | accuracy per group with its Wilson interval |
| `paired_test(first, second)` | McNemar's exact test on two paired columns |
| `comparisons(scores)` | the eleven planned tests with the Holm correction |

`python -m text2sql.evaluation test` writes `data/results/test_scores.csv`, one row per run.

| Column | Content |
|---|---|
| `qid`, `language`, `mode`, `db_id`, `difficulty` | the condition |
| `status`, `attempts`, `valid` | final status, number of attempts, whether the final statement ran |
| `lessons` | number of lessons that were in the prompt |
| `first_correct`, `correct` | whether the first and the final statement return the gold result |
| `gold_empty` | whether the gold result has no rows |
| `replayed` | whether every statement ran again exactly as logged |
| `input_tokens`, `output_tokens`, `seconds`, `cost_usd` | cost of the run |

## Acceptance checks

Each one is an automated test on small databases built for the test.

- Results match with columns or rows in another order, and with whole numbers against decimals of the same value.
- Results do not match when a row is missing, repeated or changed, when a column is extra, or when the row order differs under an `ORDER BY`.
- A run is scored on its final statement, and its first attempt is scored separately.
- A run without a statement or with a failed statement is wrong.
- A gold statement that does not run stops the scoring.
- The paired test gives the known exact p values, and 1 when no pair differs.
- The comparison table holds the eleven planned tests, and no corrected p value is below its raw p value.

## Results record

Scored on 2026-12-04 from `data/runs/test/runs.jsonl`: 1,200 runs, 1,011 right. All numbers are shown in the notebook.

| Mode | English | Roman Urdu | Gap in points | p of the gap |
|---|---|---|---|---|
| `single` | 86.5 % | 86.0 % | 0.5 | 1.00 |
| `correction` | 85.0 % | 82.5 % | 2.5 | 0.27 |
| `reflexion` | 83.5 % | 82.0 % | 1.5 | 0.45 |

| Finding | Value |
|---|---|
| Gain of `correction` over `single` | -1.5 points in English (p = 0.51), -3.5 in Roman Urdu (p = 0.039) |
| Gain of `reflexion` over `single` | -3.0 points in English (p = 0.18), -4.0 in Roman Urdu (p = 0.057) |
| Gap closed by `correction` and by `reflexion` | -2.0 points (p = 0.22) and -1.0 (p = 0.73): the gap did not shrink |
| Tests below 0.05 | 1 of 11 before the Holm correction, 0 of 11 after |
| Runs retried | 32, every one after an empty result that already matched an empty gold result |
| Wrong first attempts fixed by a retry | 0 |
| Right first attempts lost by a retry | 18 |
| Questions with a gold result that has rows | modes level: 163, 166, 164 of 190 in English, 162, 161, 161 in Roman Urdu |
| Questions with an empty gold result | 10 of 10 in `single`, 4 in `correction`, 3 in `reflexion`, in both languages |
| Noise check | the same request gave another verdict on 3 of 200 questions in each language |
| Valid SQL rate | 100 % in every condition |
| Replay check | every logged statement ran again with the same status and row count |

Reading of the result: with this model there is no measurable language gap on these questions, and retry and memory did not improve accuracy in either language. The only retry signal was an empty result, and it fired only where the gold result is empty too.

One caution. Six of the ten questions with an empty gold result are on the database `flight_2`, where all 100 city names and the airport codes of all 1,200 flights are stored with a space around them. The gold SQL may return nothing there only because of those spaces. The 18 lost answers must be judged by a person in the error analysis before the loss is reported as real harm.

## Decisions beyond the proposal

The proposal names the metrics in one line each. These choices fill the gaps and belong in the report.

- Rule 3: the match rule follows the official Spider script, so the accuracy can be compared with other work on Spider.
- Rule 5: statements run as written. Removing `DISTINCT` would change what the agent asked the database.
- Rule 9: the gap change is tested directly. Two separate gap tests cannot show that a gap got smaller.
- Rule 10: the exact form of McNemar's test, because few pairs differ. The Holm correction guards against a lucky result among eleven tests.
- Rule 12: the noise check, possible because the model is not told its number of attempts (spec 04).
- Wilson intervals on every accuracy figure.

## Known limits

- The match rule is strict. An answer with one extra column, or with a column the gold SQL repeats, is wrong even if a person would accept it. This hits both languages in the same way.
- A statement that returns no rows matches every gold result with no rows, whatever it asked.
- The gold SQL is taken as the truth. Where the stored data is dirty, as in `flight_2`, a gold result can be empty for the wrong reason, and a better answer is then counted as wrong.
- Each database has one fixed content. A wrong statement can return the gold result by luck.
- With 200 questions, a gap of a few points cannot be told from noise.
- The model knows the Spider benchmark (spec 04), so the accuracy may be higher than on unseen questions.

## Out of scope

- Labelling 40 failures by cause.
- The spelling variant questions and the demo app.

## How to run

```powershell
conda activate ai-agents
pytest tests/test_evaluation.py
python -m text2sql.evaluation pilot
python -m text2sql.evaluation test
```

No command here calls the API.
