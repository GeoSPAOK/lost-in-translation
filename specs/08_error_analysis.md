# Spec 08: Error analysis

| | |
|---|---|
| Status | done on 2026-12-06: 40 failures labelled. The owner accepted every suggested cause as drafted |
| Code | `src/text2sql/analysis.py` |
| Tests | `tests/test_analysis.py` |
| Analysis | `notebooks/08_error_analysis.ipynb` |

## Goal

The proposal asks to explain why the agent fails, through manual error analysis: 40 failures labelled by cause. This step draws 40 failed runs from the first experiment, shows each one with its evidence, and collects one cause per failure from the owner.

It calls no API. It reads the saved log and the saved scores, and it changes neither.

## Input

| Item | Value |
|---|---|
| Runs | `data/runs/test/runs.jsonl`, the 1,200 runs of the first experiment |
| Scores | `data/results/test_scores.csv`. A run failed when its final statement does not return the gold result |
| Failed runs | 189 of 1,200, on 43 of the 200 questions: 90 in English and 99 in Roman Urdu |

## Rules

1. **Sample.** 20 failed runs in English and 20 in Roman Urdu, drawn at random with seed 42. A question appears at most once per language, so 40 runs cover as many different questions as possible. The mode comes with the draw.
2. **Evidence.** Each failure is shown with the English question, the question as it was asked, the gold SQL, the final statement, both results, the first statement if a retry replaced it, whether the first statement was right, and whether the same question was answered right in the other language in the same mode.
3. **One cause per failure**, from the list below. The causes are tried in the order of the list, and the first one that fits is taken.
4. **A human decides.** The proposal says manual. A language model wrote one suggested cause with a reason for each failure, after reading the evidence. The sheet starts with that suggestion in the column `cause`. The owner checks every row, changes the cause where it is wrong, and types `yes` in `reviewed`. Only the owner fills `reviewed`. This is the method of spec 02: a draft by a model, then a decision by a person on every row.
5. **Frozen files.** `failure_suggestions.csv` is never edited. `failure_labels.csv` holds the owner's work and is written once and never overwritten.
6. **Cause list fixed before the sample.** The list was written from the proposal and tried on the 11 failed pilot runs before the 40 test failures were read.

## Causes

| Cause | Meaning |
|---|---|
| `broken by retry` | The first statement returned the gold result. A retry after an empty result replaced it with a wrong one |
| `gold in doubt` | The gold SQL or its result is questionable: it contradicts the question, returns columns nobody asked for, or depends on a tie or on dirty data. The statement is a fair answer |
| `misunderstood Roman Urdu` | Only for Roman Urdu questions: the model read the Roman Urdu wording in another sense than it has. The native speaker decides this |
| `ambiguous question` | The gold SQL is fine, but the question allows a second reading and the statement answers that one |
| `wrong table` | A table that is needed is missing, or another table is read |
| `wrong column` | The tables fit, but another column is returned, filtered, grouped or sorted |
| `wrong value` | The column fits, but it is compared with a value the data does not hold |
| `wrong logic` | Tables, columns and values fit, but the operation differs: counting, grouping, duplicates, sorting, a limit or a condition |
| `other` | None of the above. The note says what |

The proposal names four causes: wrong table, wrong column, wrong value and misunderstood Roman Urdu. The other five were added because the pilot failures did not fit the four.

## Output

| Name | Content |
|---|---|
| `failure_sample(scores)` | the 40 sampled failed runs |
| `failure_evidence(sample, scores)` | one row per failure with the evidence of rule 2 |
| `label_table(sheet_path)` | the label sheet as read, with the problems of each row |
| `data/analysis/failure_suggestions.csv` | the frozen suggestions: `suggested_cause` and `reason` per failure |
| `data/analysis/failure_labels.csv` | the label sheet. The owner fills `cause`, `reviewed` and `note` |
| `data/results/failure_causes.csv` | the finished labels, written when every row is marked `yes` |

`python -m text2sql.analysis` does the next possible step and says what is left, the way `python -m text2sql.translation` does.

## Acceptance checks

Automated tests on a small made-up project, without the API.

- The sample holds only failed runs, the same number per language, and no question twice in one language. The same seed gives the same sample.
- The evidence shows the question as asked, both statements and both results on one line each, and the first statement only when a retry replaced it.
- The sheet is created once with the suggestion in `cause` and an empty `reviewed`. A second run does not overwrite it.
- A cause outside the list is reported, and so is `misunderstood Roman Urdu` on an English question.
- `failure_causes.csv` is written only when every row is marked `yes` and passes the checks.
- On the real files, the suggestions cover exactly the 40 sampled failures.

## Pilot record

The cause list was tried on the 11 failed runs of the pilot log before the test failures were read. They fall on three questions.

| Question | Failed runs | What happened | Cause |
|---|---|---|---|
| P06 | 6 | The gold SQL returns the student id twice, the statement once. The data is the same | `gold in doubt` |
| P14 | 2 | The statement compares with `'Korea '` as written in the question. The data holds the text without the space | `wrong value` |
| P18 | 3 | "Less than any country in Asia" is read as less than every country. The gold SQL means less than at least one | `ambiguous question` |

None of the three fitted the four causes of the proposal alone, which is why the list is longer.

## Suggestions record

Written on 2026-12-06 for the 40 sampled failures. These are drafts by a language model and not results. The results are the owner's labels.

| Suggested cause | English | Roman Urdu |
|---|---|---|
| `gold in doubt` | 9 | 9 |
| `ambiguous question` | 5 | 6 |
| `broken by retry` | 3 | 1 |
| `wrong logic` | 2 | 1 |
| `wrong table` | 1 | 1 |
| `wrong column` | 0 | 1 |
| `wrong value` | 0 | 1 |
| `misunderstood Roman Urdu` | 0 | 0 |

The sample: 40 runs on 31 questions, 5 easy, 7 medium, 8 hard and 20 extra hard. 13 are from `single`, 15 from `correction` and 12 from `reflexion`.

## Labels record

Completed on 2026-12-06. The owner stated that the review was complete and accepted all 40 rows as drafted. The sheet on disk held no mark at that point, so `yes` was typed into `reviewed` for every row on the owner's instruction. No other cell was changed, and no cause differs from the suggestion.

| Cause | English | Roman Urdu | Total |
|---|---|---|---|
| `gold in doubt` | 9 | 9 | 18 |
| `ambiguous question` | 5 | 6 | 11 |
| `broken by retry` | 3 | 1 | 4 |
| `wrong logic` | 2 | 1 | 3 |
| `wrong table` | 1 | 1 | 2 |
| `wrong column` | 0 | 1 | 1 |
| `wrong value` | 0 | 1 | 1 |
| `misunderstood Roman Urdu` | 0 | 0 | 0 |
| `other` | 0 | 0 | 0 |

- In 29 of the 40 failures (72.5 percent) the gold SQL or the question leaves room, and the statement is a fair answer. The 95 percent interval is 57 to 84 percent and is a rough guide only.
- 7 failures are clear mistakes of the statement, 3 in English and 4 in Roman Urdu. 4 are right answers that a retry replaced.
- No Roman Urdu failure is labelled as a misread wording. The 9 questions that are in the sample in both languages have the same cause in both.
- 7 sampled failures were answered right in the other language in the same mode: 2 English and 5 Roman Urdu. Two of the five are clear mistakes (T059 and T181), three are `gold in doubt` or `ambiguous question`.
- In all 189 failed runs, 80 pairs of question and mode fail in both languages, 10 only in English and 19 only in Roman Urdu.

`data/results/failure_causes.csv` holds the labels. The notebook passes 10 of 10 checks.

## Decisions beyond the proposal

- Five causes were added to the four of the proposal.
- A language model suggests a cause and the owner decides. The proposal says manual and does not mention a draft. The notebook reports how often the owner changed the suggestion: 0 of 40.
- The sample has the same size in both languages, so the causes can be compared between them. It does not follow the share of each language among the failures (90 and 99).

## Known limits

- 40 of 189 failed runs are labelled. A cause with a small count can be chance.
- One person labels. No second person checks the labels, so there is no agreement figure.
- The suggestion can pull the owner towards a cause. The count of changed rows shows how independent the labels are. It is 0 of 40, so the labels are the suggestions of a model, confirmed by one person. They were not made blind.
- `gold in doubt` and `ambiguous question` are judgements. Another reader could draw the line elsewhere.
- Failures are judged on the final statement. Why the model wrote it cannot be seen, only what it wrote.

## Out of scope

- The runs of the verifier modes (specs 06 and 07).
- Any change to the scores, the match rule or the run log.

## How to run

```powershell
conda activate ai-agents
pytest tests/test_analysis.py
python -m text2sql.analysis
```

The last command calls no API. It reports how many rows are marked `yes` and, with all 40 marked, rebuilds `data/results/failure_causes.csv`. To change a label later, open `data/analysis/failure_labels.csv` in Excel, correct `cause` against the list above, save as CSV and run the command again.
