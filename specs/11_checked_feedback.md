# Spec 11: Self-correction with checked feedback

| | |
|---|---|
| Status | closed as a negative pilot result. Pilot run on 2026-12-06, no test run. The owner decided on 2026-12-06 to keep the self-correction of spec 04 and Spider's official gold SQL |
| Code | `src/text2sql/checks.py`, `src/text2sql/agent.py`, `src/text2sql/evaluation.py`, `src/text2sql/analysis.py` |
| Tests | `tests/test_checks.py`, `tests/test_analysis.py` |
| Analysis | `notebooks/11_checked_feedback.ipynb` |

## Goal

Give self-correction feedback it can rely on. In the first experiment a retry started only after an SQL error or a result with no rows. Specs 06 and 07 added a model as reviewer. This step adds a third kind of feedback: facts that a Python program reads from the statement and from the database. No model judges the answer, and the gold SQL is never read.

The step is optional and beyond the proposal. The owner asked for it on 2026-12-06. It is built and tried on the pilot questions only. Nothing of the earlier experiments is changed: their prompts, their logs and their tests stay as they are.

## Why

Self-correction does what spec 04 says, but it rarely starts, and when it starts it sometimes harms.

| Fact from earlier steps | Value |
|---|---|
| Wrong first statements in `correction` and `reflexion`, test run | 116 of 800 |
| Of these, statements that triggered a retry | 0 |
| Retries | 32, every one after an empty result that was already right |
| Wrong answers fixed and right answers lost by a retry | 0 and 18 |
| Verifier of spec 06, the same model as reviewer | 10 rejections in 794 verdicts, accuracy unchanged, twice the cost |
| Causes of 40 sampled failures, spec 08 | 29 gold in doubt or ambiguous question, 7 clear mistakes, 4 broken by a retry |

Kamoi et al., *When Can LLMs Actually Correct Their Own Mistakes? A Critical Survey of Self-Correction of LLMs*, TACL volume 12, 2024, pages 1417 to 1440 (checked on 2026-12-06 at aclanthology.org/2024.tacl-1.78). The abstract says that "self-correction works well in tasks that can use reliable external feedback", and that "no prior work demonstrates successful self-correction with feedback from prompted LLMs", except in tasks that suit it exceptionally well. Spec 06 fits the second sentence. This step tries the first.

**What reliable means here.** A check is a program. The same statement on the same database always gives the same finding. A finding is a fact, for example "no row holds this value", and not an opinion about the answer. A check that is not sure says nothing.

**The example of the owner.** The question asks for female students. If the model writes `WHERE Sex = 'female'` and the column holds `F` and `M`, a program can see that and show the stored values. If the model writes no condition on sex at all, a program would have to understand the question to notice it. That case stays open (see Known limits).

## Input

| Item | Value |
|---|---|
| Questions | the 20 pilot questions in English and in Roman Urdu |
| Databases and SQL tool | the same as spec 04. The SQL tool now also lists the columns a statement reads |
| Model and settings | the same as spec 04: `claude-sonnet-5-5`, effort `high` |
| Generator prompt | unchanged, fingerprint `d23d9e11970b` |
| Earlier pilot runs | `data/runs/pilot/runs.jsonl`, read only |

## Rules

1. **Two new modes.** They sit next to the modes of specs 04 and 06. No old mode is run again.

   | Mode | Attempts | A retry starts after | Memory |
   |---|---|---|---|
   | `correction` | up to 3 | an SQL failure or an empty result | no |
   | `reflexion` | up to 3 | an SQL failure or an empty result | yes |
   | `checked` | up to 3 | an SQL failure, an empty result or a finding of a check | no |
   | `checked_reflexion` | up to 3 | an SQL failure, an empty result or a finding of a check | yes |

2. **One thing added.** `checked` is `correction` plus the checks, and `checked_reflexion` is `reflexion` plus the checks. Every rule of spec 04 stays in force.
3. **Same generator.** The request for SQL is the one of spec 04: same system prompt, same tool, same settings. The first request of `checked` is the same request as the first of `single` and `correction`. Only the note after a statement differs.
4. **Three checks.** They run on a statement that ran, with rows or without.

   | Check | Looks at | Finding |
   |---|---|---|
   | Stored value | every quoted text that the statement compares with a column, with `=`, `!=`, `<>`, `LIKE` or `IN` | the column holds no such value, and how the column holds it instead: the same text in another case or with other spaces, values that contain it, or all values when the column has at most 8 |
   | Only NULL | the result | the result is one row that holds nothing but NULL, which an aggregate returns when no row matches |
   | Question value | every quoted text and every number of two or more digits in the question | the statement does not contain it. Case and spaces at the ends are ignored |

5. **Silent when unsure.** The stored value check speaks only when SQLite itself reports that the statement reads the column. It says nothing about a text compared with a function call, a text on the left side of a comparison, a text in double quotes or a lookup that fails. Numbers of one digit are skipped, because "top 3" or "at least 2" can be written in other ways.
6. **What the checks never read.** The gold SQL, the gold result, the difficulty level and the other language of the question. They send no request to a model. Their only inputs are the question, the statement, its result and the database.
7. **Note after a finding.** The model receives the result of its statement and the findings as a list of facts. It may send a corrected statement, or it may send the same statement again. Sending it again confirms it and ends the run. The checks advise and the generator decides.
8. **Empty result.** The empty result rule of spec 04 stays. The note also carries the findings, and it names the texts that are stored exactly as the statement writes them. The model can then tell an empty result that comes from a misspelled value from one that is the answer.
9. **Once per run.** A finding is sent once. A later statement of the same run is not stopped by a fact the model has already seen.
10. **No checks.** A failed statement gets its error back as in `correction`. The third statement is final and is not checked, because nothing could follow.
11. **Lesson.** In `checked_reflexion`, after a question where a statement failed, returned no rows or got a finding, the model writes one lesson. The memory works as in spec 04, starts empty and shares nothing with the other modes.
12. **Cost.** A run sends at most 3 requests for SQL. A statement without a finding costs nothing extra.
13. **Fingerprint.** The check notes, the lesson request, the patterns and the limits of the checks have a fingerprint of their own. A record of the new modes stores `generator+checks`, and its log refuses every other stamp.
14. **Development.** The checks were written and changed on the pilot questions only. The gold SQL is read only by the scorer, after a run is logged.
15. **Scoring.** The scorer and the match rule of spec 05 are used unchanged. A log of the new modes gets three more columns (see Output).
16. **Order of work.** Pilot, freeze, gold review by the owner, approval of the cost, test run. The work stopped after the pilot (see Decision record).

## Gold review before a test run

Asked for by the owner on 2026-12-06: questionable gold answers are verified by hand before any further experiment. After the pilot the owner decided to keep the official gold SQL, so the review is not pursued (see Decision record). The rules below describe the sheets as they were built.

17. **Why first.** A check can lead the agent away from the gold SQL where the gold SQL is the questionable side. An example is a gold result that is empty, where a repaired statement returns rows and counts as wrong (spec 05 on `flight_2`). Without verified gold answers a test run of this step could not be read.
18. **Sheets.** `data/analysis/gold_review_test.csv` lists every test question that at least one logged test run got wrong. `gold_review_pilot.csv` does the same for the pilot questions. A row shows the question in both languages, the gold SQL and its result, the wrong statement sent most often and its result, the number of wrong runs, and the causes of spec 08 where one was labelled. The code writes each sheet once and never overwrites it.
19. **Verdict.** The owner fills `gold_verdict` with `right`, `wrong` or `ambiguous`, marks `reviewed` with `yes` and may add a note. Only the owner decides a row. No model suggests a verdict.
20. **Use.** No gold SQL is edited, so every earlier score stays as it is. A verdict feeds no result.

## Planned tests

No test is run on the pilot: 20 questions cannot show a difference. The tests for a test run were fixed before any test log of the new modes existed. No test run is planned (see Decision record). They mirror spec 06: McNemar's exact test on the same 200 questions, two-sided, with the Holm correction over the twelve.

| Question | Test | Count |
|---|---|---|
| Is there a language gap with checks? | English minus Roman Urdu in `checked` and in `checked_reflexion` | 2 |
| Do the checks beat a single attempt? | `checked` minus `single`, in each language | 2 |
| Do the checks add to execution feedback? | `checked` minus `correction`, in each language | 2 |
| Does memory help on top of the checks? | `checked_reflexion` minus `checked`, in each language | 2 |
| Do the checks add to the memory mode? | `checked_reflexion` minus `reflexion`, in each language | 2 |
| Does the gap shrink? | gap in `single` minus gap in `checked`, and minus gap in `checked_reflexion` | 2 |

Reported next to them, as in spec 06: the control on first statements, answers fixed and broken inside a run, and the quality of the checks (the share of wrong and of right first statements that got a finding).

**Expectation, written before the pilot.** The gain can only be small. Of the 40 failures of spec 08, about 5 are of a kind these checks can see: 1 wrong value and 4 answers broken by a retry after an empty result. The 29 with a gold SQL in doubt or an ambiguous question are out of reach of any feedback that does not know the intended answer.

## Output

`src/text2sql/checks.py`

| Name | Does |
|---|---|
| `check_statement(db_path, question, sql, result, known)` | runs the three checks and returns `problems`, the findings not sent before, and `stored`, the texts found as written |
| `how_stored(db_path, table, column, text, pattern)` | says how a column holds a text that it does not hold as written |

Additions elsewhere.

| Name | Does |
|---|---|
| `db.run_query` | its result has one more field, `reads`: the tables and columns SQLite read for the statement |
| `config.CHECKED_MODES` | the two new modes, kept apart from `MODES` so the first fingerprint stays |
| `agent.answer(...)` | now also runs the two new modes |
| `agent.CHECKS_ID` | the fingerprint of the checks |
| `agent.run_benchmark(..., checks=True)` | runs the two new modes into the log `<split>_checked` |
| `evaluation.CHECKED_TESTS` | the twelve planned tests of this spec |
| `analysis.gold_sheet(split)` | writes the gold review sheet of a split once, then reads it and lists what each row lacks |

A record of the new modes has the fields of spec 04, with two differences: `attempts[].checks` holds the findings and the stored texts of that statement, or nothing when it was not checked, and `prompt` holds both fingerprints.

`python -m text2sql.evaluation pilot --name pilot_checked` writes `data/results/pilot_checked_scores.csv` with the columns of spec 05 and three more.

| Column | Content |
|---|---|
| `checks` | number of statements of the run that got a finding |
| `first_check` | `finding` or `clean` for the first statement, `none` when it failed and was not checked |
| `kept` | whether the run ended with the generator sending its last statement again |

## Acceptance checks

Each one is an automated test with a scripted client or no client at all, so the tests cost nothing.

- A text that is stored as written gives no finding. A text in another case, with a stray space or with a wrong spelling gives one that shows the stored form.
- The check follows an alias, a join, an `IN` list and a `LIKE` pattern, and stays silent on a function call and on a column the statement does not read.
- A result of one NULL gives a finding. A quoted text or a longer number of the question that the statement lacks gives one, and a number of one digit gives none.
- No finding holds the gold SQL, and the checks send no request.
- A clean first statement ends a `checked` run after one request, and that request is the same as in `correction`.
- A finding goes back with the result. A corrected statement is checked again, and the same statement sent again ends the run.
- A finding is sent once per run. An empty result gets the findings and the stored texts in its note.
- A failed statement and the third statement are not checked.
- `checked_reflexion` writes a lesson after a finding and none after a clean first statement.
- A full run logs every condition of the new modes once, with both fingerprints. Logs of other experiments are refused.
- The fingerprints `d23d9e11970b` and `09f096fa063b` are unchanged, and the fingerprint of the checks is pinned.
- The gold review sheet lists every failed test question once, is never overwritten, and reports what is missing.

## Pilot record

Run on 2026-12-06 with `python -m text2sql.agent pilot --checks --budget 1`: 20 questions, 2 languages, 2 modes. The checks were written once and were not changed after the run. The log is `data/runs/pilot_checked/runs.jsonl`.

**Before the run, at no cost.** The checks ran over the 98 distinct statements of the earlier pilot logs, which were written before the checks existed.

| Statements of the earlier pilot logs | Count | With a finding |
|---|---|---|
| returned rows and match the gold result | 57 | 0 |
| returned rows and do not match it | 23 | 1 |
| returned no rows and match it | 15 | 12 |
| returned no rows and do not match it | 3 | 3 |

The findings sit on three questions: `'Korea '` for the stored `'Korea'` (P14), `'APG'` and `'CVO'` for the stored `' APG'` and `' CVO'` (P10), and `'math'` for the stored `'Math'` in one Roman Urdu statement (P12).

**The run.**

| Item | Value |
|---|---|
| Runs | 80, every condition once, stamp `d23d9e11970b+07a31a40de7e` |
| Requests sent | 102: 94 for SQL and 8 for a lesson |
| Statements with an SQL error, responses cut short or refused | 0 |
| Statements checked | 88 |
| Runs with a finding | 8: P10 and P14 in every condition. All 8 findings are true, and the model changed its statement after every one |
| Findings on a statement that returned rows | 0. All 8 came after an empty result |
| Runs with a retry | 14, every one after an empty result: P10, P13 and P14 in every condition, P20 in `checked_reflexion` |
| Empty results confirmed | 4 of 4 on P13, where the note named `'Europe'` as stored. All 4 are right |
| Answers fixed and answers lost inside a run, against the gold SQL | 4 on P14 and 4 on P10 |
| Right answers of 40 | `checked` 35 and `checked_reflexion` 31, against 37 in `correction` and 37 in `reflexion` |
| By language | `checked` 18 in English and 17 in Roman Urdu, `checked_reflexion` 17 and 14 |
| Lessons written | 8, in the prompt of 4 later runs |
| Cost and time per run | 0.58 cents and 3.0 seconds, against 0.57 cents and 3.2 seconds in `correction` |
| Cost of the pilot | 0.46 USD |

**Reading.**

- The checks work as built. They found the two values of the pilot set that are stored in another form, said nothing about a right statement that returned rows, and cost nothing extra.
- Against the gold SQL they did not help. P14 is fixed, as `correction` also fixes it through the empty result rule. P10 is lost in all 4 runs: `flight_2` stores airport codes with a space in front, the gold SQL compares with `APG` and returns nothing, and the agent now removes the space and returns 7 airlines.
- The lesson of P10 went into the prompt of P20 in `checked_reflexion`. The agent removed the space there too and found that every airport has a flight. The gold SQL of P20 keeps the space and returns all 100 airports. Both runs count as wrong.
- Without P10 and P20 the four modes stand at 33, 33, 33 and 31 of 36. The last two wrong runs are first statements of `checked_reflexion` in Roman Urdu (P04 and P11) that got no finding and had no lesson in the prompt.
- In this pilot the checks never started a retry of their own. They changed what the note after an empty result says. Whether they catch a wrong statement that returns rows could not be seen: the earlier logs hold one such case in 23.
- The pilot result is negative against the gold SQL and stands as it is. No check was changed to avoid it.

**What follows.** The result depends on gold answers that are in doubt, which is the case rule 17 names. The two gold review sheets were written on 2026-12-06 with 44 test questions and 7 pilot questions. No test run was made. The decision of the owner follows in the next section.

## Decision record

Taken by the owner on 2026-12-06, after the pilot.

- **The method stays as it was.** The self-correction and the Reflexion memory of spec 04 remain the methods of the project. The checked modes are used for no result, are not run on the test questions and are not offered on the chat page.
- **Spider's official reference answers are kept.** No gold SQL is corrected, replaced or excluded. Every score of the project stays a score against the official gold SQL.
- **The limitation is documented.** Accuracy fell in the pilot although the feedback was true. Part of the fall is an evaluation gap: corrections that the database supports disagree with the official gold SQL. That is the case in 6 of the 8 runs that the new modes lost against `correction` and `reflexion`, all on P10 and P20. Other errors contributed too: the other 2 are first statements that no check concerns.
- **The negative result is kept.** The log, the scores, the code and this record stay in the repository.
- **The gold review is not pursued.** The two sheets stay as a list of the evidence. Their verdict columns are optional and feed no result.

## Decisions beyond the proposal

The whole step is beyond the proposal. These are the choices inside it.

- **Python explores the database, not the model.** A tool that lets the model look at the data before it answers would need another system prompt, because the frozen one says that every statement counts as the answer. The first request would differ, and a gain could not be told apart from the new prompt. Here the first request is unchanged and the comparison with `correction` shows the checks alone.
- **Facts, not verdicts.** The note says what the data holds and leaves the decision to the generator. Spec 06 showed that a right answer can be lost when feedback is followed.
- **Silence over guessing.** A missed mistake leaves a run as it would have been in `correction`. A false alarm costs a request and can break a right answer.
- **No SQL parser.** SQLite reports the columns a statement reads, and one pattern finds the quoted texts. That needs no new dependency and is exact about the table a column belongs to.
- **No check on a missing condition.** Whether a question needs a condition that the statement lacks cannot be read from the text by a program. The question value check covers the part that can: values the question spells out.
- **The gold review does not edit the benchmark.** Verdicts are kept beside the gold SQL, so every earlier result can still be rebuilt.

## Known limits

- The checks see a wrong value, a result of NULL and a dropped value. They do not see a wrong table, a wrong join, a wrong aggregate or a missing condition on a value the question does not spell out.
- A fact can be true and still mislead. The question may quote a value the database holds in another form on purpose, and the gold SQL may expect no rows.
- The stored value check reads only comparisons of a plain column with a text in single quotes. The pilot statements of this model use no other form, but another model may.
- This step was designed after the results and the error analysis of the test set were known. A test run on the same 200 questions would be a follow-up and not a blind test, as in spec 06.
- 20 pilot questions show whether the checks work as built. They cannot show a gain in accuracy.
- The gold review covers questions that a run got wrong. A gold SQL that is wrong in the same way as every statement of the agent stays unseen.

## Out of scope

- Any change to the generator prompt, the earlier experiments or their tests.
- A test run of the new modes. The owner decided against one on 2026-12-06.
- A tool for the model to explore the database, and a model that writes the checks.
- The chat page: it keeps the three modes of spec 04.

## How to run

```powershell
conda activate ai-agents
pytest tests/test_checks.py
python -m text2sql.agent pilot --checks --budget 1
python -m text2sql.evaluation pilot --name pilot_checked
python -m text2sql.analysis --gold
```

The third command calls the paid API. It writes `data/runs/pilot_checked/runs.jsonl` and skips every run that is already in the log. The last command calls no API: it writes a gold review sheet when it is missing and counts the verdicts, which are optional.
