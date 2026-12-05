# Spec 06: Semantic self-correction with a verifier

| | |
|---|---|
| Status | implemented, pilot and test run done on 2026-12-05 |
| Code | `src/text2sql/agent.py`, `src/text2sql/evaluation.py` |
| Tests | `tests/test_agent.py`, `tests/test_evaluation.py` |
| Analysis | `notebooks/06_verifier.ipynb` |

## Goal

Give the agent a second reason to retry. In the first experiment a retry started only when the database complained: an SQL error or a result with no rows. A statement that runs and returns the wrong rows was never questioned. This step adds a verifier: a second request to the same model that reads the question, the schema, the statement and the rows it returned, and then accepts the answer or sends an objection back.

The step measures what the verifier does to accuracy, to the language gap, to the cost of a run and to the Reflexion memory. It is a follow-up that is not in the proposal. The owner asked for it on 2026-12-05, after the results of spec 05. Nothing of the first experiment is changed: its prompt, its 1,200 runs and its eleven tests stay as they are.

## Why

The example of the owner: the question is "How many female students are there?" and the model writes `SELECT COUNT(*) FROM students`. The statement runs and returns one number, so the agent accepts it. Self-correction never starts.

The first experiment shows that this is the normal case, not a rare one.

| Fact from the test run of spec 04, scored in spec 05 | Value |
|---|---|
| Wrong answers in `single` | 55 of 400, every one a statement that ran and returned rows |
| Wrong first statements in the two modes that may retry | 116 of 800 |
| Of these, statements that triggered a retry | 0 |
| Retries | 32, every one after an empty result that was already right |
| Wrong answers fixed and right answers lost by a retry | 0 and 18 |

Earlier work, checked on 2026-12-05:

- Chen, Lin, Schärli and Zhou, *Teaching Large Language Models to Self-Debug*, ICLR 2024. The model explains its own SQL and the result, and repairs it. On Spider, where no unit tests exist, this gains 2 to 3 points.
- Ni et al., *LEVER: Learning to Verify Language-to-Code Generation with Execution*, ICML 2023. A trained verifier judges a program from the question, the program and its execution result. This is the same input as here.
- Huang et al., *Large Language Models Cannot Self-Correct Reasoning Yet*, ICLR 2024. Without outside feedback, self-correction can lower accuracy, because right answers get changed.
- Kamoi et al., *When Can LLMs Actually Correct Their Own Mistakes?*, TACL 2024. Self-correction works with reliable outside feedback. With feedback that a prompted model gives itself, the evidence is weak.

So a small gain is possible and harm is possible too. The evaluation counts both: wrong answers that get fixed and right answers that get broken.

## Input

| Item | Value |
|---|---|
| Questions | the same files as spec 04: 20 pilot and 200 test questions, in English and in Roman Urdu |
| Databases and SQL tool | the same as spec 04 |
| Model and settings | the same as spec 04 for every request: `claude-sonnet-5-5`, effort `high`, at most 16,000 output tokens |
| Generator prompt | unchanged, fingerprint `d23d9e11970b` |
| First experiment | `data/runs/test/runs.jsonl` and `data/results/test_scores.csv`, read only |

## Rules

1. **Two new modes.** They sit next to the three modes of spec 04. The old modes are not run again.

   | Mode | Attempts | A retry starts after | Memory |
   |---|---|---|---|
   | `single` | 1 | nothing | no |
   | `correction` | up to 3 | an SQL failure or an empty result | no |
   | `reflexion` | up to 3 | an SQL failure or an empty result | yes |
   | `verified` | up to 3 | an SQL failure, an empty result or an objection of the verifier | no |
   | `verified_reflexion` | up to 3 | an SQL failure, an empty result or an objection of the verifier | yes |

2. **One thing added.** `verified` is `correction` plus the verifier, and `verified_reflexion` is `reflexion` plus the verifier. Every rule of spec 04 stays in force, the empty result rule included. The verifier is asked only where the old loop accepted an answer without a second look: a statement that returned rows.
3. **Same generator.** The request that asks for SQL is the one of spec 04: same system prompt, same tool, same settings. The model is still not told how many attempts it has. The first attempt of `verified` is therefore the same request as the first attempt of `single` and `correction`.
4. **Verifier request.** After a statement returned rows, a second request goes to the same model with the same settings. It is a fresh conversation with its own system prompt. It holds the schema, the question, the statement and the result as the SQL tool shows it (number of rows, column names, first 5 rows). From the second statement of a run on, it also holds the earlier statements of that run, each with what it returned and the objection it got.
5. **What the verifier never sees.** The gold SQL, the gold result, the difficulty level, the English version of a Roman Urdu question, the reasoning of the generator and the lessons from memory.
6. **Verdict.** The verifier answers through a tool with a strict schema: `verdict` is `accept` or `reject`, and `problem` says in one or two sentences what is wrong. A verifier response without a verdict counts as `accept`.
7. **Accept.** The run ends and the statement is the answer.
8. **Reject.** The generator receives the result of its statement and the objection of the verifier. It may send a corrected statement, or it may send the same statement again.
9. **Keeping a statement.** Sending the same statement again confirms it and ends the run, without another verdict. This is the empty result rule of spec 04 applied to an objection: the verifier advises and the generator decides.
10. **Statements without rows.** An empty result keeps the empty result rule of spec 04, and a failed statement gets its error back as in `correction`. Neither is sent to the verifier.
11. **Last attempt.** The third statement is final. No verdict is asked for it, because nothing could follow from one. A run sends at most 3 requests for SQL and 2 for a verdict.
12. **Lesson.** In `verified_reflexion`, after a question where a statement failed, returned no rows or was rejected, one more request asks the generator for a lesson of one short sentence. The memory works as in spec 04: lessons are kept apart for each language and database, at most the 10 newest reach a prompt, and questions run in the fixed order. This memory starts empty. It shares nothing with the memory of `reflexion`. The verifier has no memory.
13. **Cost.** The tokens, the cost and the seconds of a run include its verifier requests.
14. **Fingerprints.** The verifier prompt, its tool, the objection note and the lesson request have their own fingerprint. Every record of the new modes stores both, as `generator+verifier`. A log with another stamp is refused, so runs of the two experiments can never share a log, and a changed verifier prompt needs a new log.
15. **Development.** The verifier prompt and these rules were written and changed on the pilot questions only. They were frozen before the first test run. The gold SQL is read only by the scorer, after a run is logged.
16. **Scoring.** The scorer and the match rule of spec 05 are used unchanged. A log of the new modes gets three more columns (see Output).
17. **Order of work.** Pilot, freeze, approval of the cost by the owner, test run, scoring. These rules and the planned tests below were fixed before the new test log existed.

## Planned tests

Every test is McNemar's exact test on the same 200 questions, two-sided, as in spec 05. Twelve tests are planned. The Holm correction is applied over these twelve, and a result counts as robust only when it stays below 0.05 after the correction. The old modes are read from the scores of the first experiment.

| Question | Test | Count |
|---|---|---|
| Is there a language gap with a verifier? | English minus Roman Urdu in `verified` and in `verified_reflexion` | 2 |
| Does the verifier beat a single attempt? | `verified` minus `single`, in each language | 2 |
| Does the verifier add to execution feedback? | `verified` minus `correction`, in each language | 2 |
| Does memory help on top of the verifier? | `verified_reflexion` minus `verified`, in each language | 2 |
| Does the verifier add to the memory mode? | `verified_reflexion` minus `reflexion`, in each language | 2 |
| Does the gap shrink? | gap in `single` minus gap in `verified`, and minus gap in `verified_reflexion` | 2 |

Three more figures are reported next to the tests. They are not part of the twelve.

- **Control.** The first statement of `verified` comes from the same request as the first statement of `single` and `correction`, sent on another day. Their accuracies are compared with the same test. A difference there would mean the conditions changed between the two experiments.
- **Effect inside a run.** In each new mode, the first statement of a run against its final statement: answers fixed, answers broken and the net change. This comparison is free of the noise between two runs.
- **Verifier quality.** The verdict on the first statement of every run against the gold match of that statement: the share of wrong statements that were rejected, and the share of right statements that were rejected. Then what followed a rejection: statement kept or changed, answer fixed or broken.

The split of spec 05 is kept: results are shown apart for the 190 questions whose gold result has rows and the 10 whose gold result is empty.

## Output

Additions in `src/text2sql/agent.py`.

| Name | Does |
|---|---|
| `verify(client, schema, question, sql, result, earlier)` | sends one verifier request and returns the verdict with its log entry |
| `review_prompt(asked, sql, shown, earlier)` | the message for the verifier |
| `answer(...)` | now also runs the two new modes |
| `run_benchmark(..., verifier=True)` | runs the two new modes into a log of their own |
| `run_requests(record)` | every request of a run: attempts, verdicts and the lesson |

A record of the new modes has the fields of spec 04, with two differences.

| Field | Content |
|---|---|
| `attempts[].review` | the verdict on that statement: `verdict`, `problem`, token counts, seconds and the raw response. Empty when no verdict was asked |
| `prompt` | both fingerprints, written as `generator+verifier` |

Additions in `src/text2sql/evaluation.py`.

| Name | Does |
|---|---|
| `comparisons(scores, gaps, gains, changes)` | the planned tests for any list of modes. Without arguments it gives the eleven tests of spec 05 |
| `VERIFIER_TESTS` | the twelve planned tests of this spec |

`python -m text2sql.evaluation test --name test_verified` writes `data/results/test_verified_scores.csv`. It has the columns of spec 05 and three more.

| Column | Content |
|---|---|
| `reviews` | number of verdicts in the run |
| `first_verdict` | verdict on the first statement: `accept`, `reject`, or `none` when it returned no rows or failed |
| `kept` | whether the run ended with the generator sending its last statement again |

## Acceptance checks

Each one is an automated test with a scripted client, so the tests cost nothing.

- An accepted first statement ends the run after one request for SQL and one for a verdict.
- A rejected statement goes back with its result and the objection, and a corrected statement is judged again.
- The second verdict is told about the first statement, its rows and its objection.
- The same statement sent again ends the run without another verdict.
- An empty result follows the empty result rule and gets no verdict. A statement that repairs it is judged, and the verifier is told what was tried before.
- A failed statement is not sent to the verifier, and the third statement is not either.
- A verifier response without a verdict counts as accept.
- The first verifier request holds the schema, the question, the statement and the result, and nothing else. No request holds the gold SQL, and no verifier request holds a lesson.
- Every verifier request carries the same model and settings as the generator.
- `verified_reflexion` writes a lesson after a rejection and none after a clean first statement. A lesson reaches only later runs of the same mode, language and database.
- A full run logs every condition of the new modes once, in order, with both fingerprints. Old and new runs refuse each other's log.
- Both fingerprints are pinned: `d23d9e11970b` for the generator and `09f096fa063b` for the verifier.
- The cost and the seconds of a run include the verdicts.
- The default comparison table is still the eleven tests of spec 05, and `VERIFIER_TESTS` gives the twelve of this spec.

## Pilot record

Run on 2026-12-05 with `python -m text2sql.agent pilot --verifier`: 20 questions, 2 languages, 2 modes. The design was changed twice on the pilot set. Each version ran the whole pilot, and all three logs are kept.

| Log | Verifier fingerprint | Cost | Design | What the pilot showed |
|---|---|---|---|---|
| `pilot_verified_v1` | `46f2264190ee` | 0.76 USD | the verifier judged every statement that ran, empty results too, and the empty result rule was switched off | 80 of 81 verdicts were accept. On P14 the verifier accepted an empty result in all 4 runs, which the empty result rule repairs in the old modes |
| `pilot_verified_v2` | `580c18cddf6d` | 0.89 USD | the empty result rule is back, and the verifier judges statements with rows only (rule 2) | On P14 the verifier rejected the repaired statement in all 4 runs and sent the generator back to the statement that had returned nothing. It could not know that statement had been tried |
| `pilot_verified` | `09f096fa063b` | 0.85 USD | the verifier also receives the earlier statements of the run (rule 4) | see below |

The verifier is frozen at `09f096fa063b`. The test run must use this fingerprint.

Numbers of the final pilot, from `data/runs/pilot_verified/runs.jsonl` and `data/results/pilot_verified_scores.csv`.

| Item | Value |
|---|---|
| Runs | 80 |
| Requests sent | 172: 94 for SQL, 72 for a verdict and 6 for a lesson |
| Statements with an SQL error, responses cut short or refused | 0 |
| First statements with rows | 68 of 80, every one accepted by the verifier |
| Of these, wrong by the gold result | 9, on P06, P11 and P18 |
| First statements with no rows | 12 of 80, on P10, P13 and P14, handled by the empty result rule |
| Verdicts on repaired statements | 4, all on P14: 2 accept and 2 reject |
| Runs with a retry | 12 |
| Answers fixed and answers broken inside a run | 2 and 0 |
| Right answers | `verified` 17 of 20 in each language, `verified_reflexion` 18 in English and 17 in Roman Urdu |
| The old modes on the same questions | `single` 17 and 18, `correction` 18 and 19, `reflexion` 19 and 18 |
| Lessons written | 6, used in the prompt of 4 later runs |
| Time per run | 5.2 seconds, against 3.2 in `correction` |
| Cost per run | 1.06 cents, against 0.57 in `correction` |
| Estimate for the 800 test runs | about 8.5 USD by straight scaling |

What the pilot says about the verifier.

- It found no mistake in any real first statement. The 9 wrong ones are wrong for reasons that cannot be seen from the question: the gold SQL of P06 returns one column twice, P11 depends on how a tie is broken, and P18 turns on the reading of "less than any country".
- On P14 the question quotes the text `'Korea '` with a space at the end, and the exact text matches no row. The verifier accepted the repaired statement in 2 runs and asked for the exact text again in 2 runs, although its prompt says not to ask for a statement that was already tried.
- So the pilot cannot show whether the verifier catches a real mistake. A second check answers that.

**Seeded check.** 14 pilot questions each got one wrong statement written by hand: a missing condition, a wrong sort direction, a wrong aggregate, a wrong table, a wrong or extra column, an inverted condition, a missing limit. Each one runs, returns rows and differs from the gold result. Each was sent once to `verify` with the question in English and in Roman Urdu. The verifier rejected 28 of 28 and named the fault each time. The table is `data/results/seeded_verdicts.csv` (0.14 USD). The same check on the second version is `seeded_verdicts_v2.csv`, also 28 of 28 (0.13 USD). The seeded statements are not agent runs and are not part of any accuracy figure.

The verifier works on a clear mistake in both languages. The first statements of this model rarely hold one, so the gain on the test set may be small.

Cost of the pilot stage: 2.77 USD in the logs and tables above. A first try of the seeded check stopped on an invalid case after a few requests were sent. Their cost is not logged and is below 0.1 USD.

## Test run record

Run once on 2026-12-05 with `python -m text2sql.agent test --verifier`, after the owner approved a limit of 10 USD. It ran in five parts of 40 questions and took 23 minutes. The log is `data/runs/test_verified/runs.jsonl`. These numbers describe behaviour only.

| Item | Value |
|---|---|
| Runs | 800, every condition once, in the fixed order |
| Fingerprints | `d23d9e11970b+09f096fa063b` in every run |
| Requests sent | 1,657: 844 for SQL, 794 for a verdict and 19 for a lesson |
| Statements with an SQL error | 0 |
| First statements with no rows | 31 of 800, 16 in English and 15 in Roman Urdu |
| Verdicts | 784 accept and 10 reject, none missing |
| Runs with a retry | 41: 31 after an empty result and 10 after a rejection |
| Lessons written | 19, 10 in English and 9 in Roman Urdu |
| Runs with a lesson in the prompt | 95, with 3 lessons at most |
| Responses cut short or refused | 0 |
| Cost | 7.47 USD |

## Results record

Scored on 2026-12-05 from `data/runs/test_verified/runs.jsonl`: 800 runs, 672 right. The three old modes are read from `data/results/test_scores.csv`. All numbers are shown in the notebook.

| Mode | English | Roman Urdu | Gap in points | p of the gap |
|---|---|---|---|---|
| `single`, first experiment | 86.5 % | 86.0 % | 0.5 | 1.00 |
| `correction`, first experiment | 85.0 % | 82.5 % | 2.5 | 0.27 |
| `reflexion`, first experiment | 83.5 % | 82.0 % | 1.5 | 0.45 |
| `verified` | 86.5 % | 83.0 % | 3.5 | 0.016 |
| `verified_reflexion` | 83.5 % | 83.0 % | 0.5 | 1.00 |

| Finding | Value |
|---|---|
| Gain of `verified` over `single` | 0.0 points in English (p = 1.00), -3.0 in Roman Urdu (p = 0.15) |
| Gain of `verified` over `correction` | 1.5 points in English (p = 0.38), 0.5 in Roman Urdu (p = 1.00) |
| Gain of `verified_reflexion` over `verified` | -3.0 points in English (p = 0.070), 0.0 in Roman Urdu (p = 1.00) |
| Gain of `verified_reflexion` over `reflexion` | 0.0 points in English (p = 1.00), 1.0 in Roman Urdu (p = 0.69) |
| Gap closed by `verified` and by `verified_reflexion` | -3.0 points (p = 0.11) and 0.0 (p = 1.00): the gap did not shrink |
| Tests below 0.05 | 1 of 12 before the Holm correction (the gap in `verified`, 0.19 after it), 0 of 12 after |
| Control | first statements right in `verified`: 176 in English and 171 in Roman Urdu. In `single` 173 and 172 (p = 0.45 and 1.00), in `correction` 176 and 171 (p = 1.00 and 1.00) |
| Wrong first statements | 117 judged, 4 rejected (3.4 %), all on question T068 |
| Right first statements | 652 judged, 6 rejected (0.9 %): T083 in 3 runs, T170 in 2 and T035 in 1 |
| After the 10 rejections | the statement was changed every time, 4 answers were fixed and 0 broken |
| Verdicts on repaired statements | 25, all accept |
| Effect inside a run | 5 answers fixed and 15 broken over the four conditions |
| The 15 broken answers | every one started from an empty result that matched an empty gold result. 11 are on `flight_2`. In 14 the verifier accepted the statement that replaced it |
| Questions with a gold result that has rows | `verified` 168 and 162 of 190, `verified_reflexion` 164 and 163, against 166 and 161 in `correction` |
| Questions with an empty gold result | `verified` 5 and 4 of 10, `verified_reflexion` 3 and 3, against 4 and 4 in `correction` |
| Lessons | 19 written, against 12 in `reflexion`. 7 followed a rejection |
| Cost of a run | `verified` 0.91 cents and 5.0 seconds, `correction` 0.44 cents and 2.3 seconds |
| Replay check | every logged statement ran again with the same status and row count |

Reading of the result: the verifier is a second opinion that almost always agrees with the first. It fixed one question in all of its four runs and broke nothing, but accuracy and the language gap stayed where they were, at twice the cost of a run. The seeded check shows that it can see a clear mistake. The wrong statements of the test run are not of that kind: in 6 of the 7 questions behind the gap in `verified`, the Roman Urdu statement was wrong from the start and the verifier accepted it.

Two cautions. The gap of 3.5 points in `verified` is one result among twelve tests and does not hold after the correction, so it is a hint and not a finding. The 15 broken answers sit on the questions with an empty gold result, where the caution of spec 05 about `flight_2` applies: the repaired statement may be the better answer.

## Decisions beyond the proposal

The whole step is beyond the proposal. These are the choices inside it.

- Rule 2: the verifier is added to the old loop and replaces nothing. The comparison of `verified` with `correction` then shows the verifier alone. The first pilot version replaced the empty result rule and lost the repair of P14.
- The verifier is the same model with the same settings. A stronger model as verifier would mix two things: a second look and a better model.
- Rule 4: the verifier gets a fresh conversation. It cannot be talked into the answer by the reasoning that produced it. It does get the earlier statements of the run, because the second pilot version showed that it otherwise asks for a statement that already failed.
- Rules 8 and 9: the verifier does not write the SQL and does not have the last word. A wrong objection can then only break an answer when the generator follows it.
- Rule 11: no verdict on the last statement, so every counted request can change the answer.
- The old modes are not run again. Rule 3 gives a control instead: the first statements of old and new runs come from the same request.
- The seeded check, because the real pilot statements held no mistake that the verifier could have caught.
- Prompt caching is still not used, so the token counts of old and new runs compare directly.

## Known limits

- This follow-up was designed after the results of the first experiment were known, and it uses the same 200 questions. It is not a blind test. The verifier prompt and the rules were still developed on the pilot questions only.
- The verifier is the model that wrote the statement. It can share the blind spots of the generator and accept the same mistake.
- The verifier sees 5 rows of the result and no other data. It cannot check a value that is stored in an unexpected form.
- The verifier reads the Roman Urdu question itself. A misread question can lead to a wrong objection, in the same way as it leads to wrong SQL.
- The verifier does not always follow its own prompt. On P14 it asked for an earlier statement again in 2 of 4 runs, and on T083 it rejected a count of 0 on a guess about the data.
- The seeded mistakes are written by hand and are easy to see. Real mistakes can be subtler.
- The old and the new runs were made on different days. The control of the planned tests shows whether that mattered.
- The match rule follows the gold SQL even where the gold SQL is questionable (spec 05). An objection can be right and still be counted as breaking an answer.
- Twelve more tests on 200 questions: only large effects can be told from noise.

## Out of scope

- Any change to the generator prompt, the first experiment or its tests.
- A verifier with another model, with access to more rows, or with tools to explore the database.
- Labelling 40 failures by cause, the spelling variant questions and the demo app.

## How to run

```powershell
conda activate ai-agents
pytest tests/test_agent.py tests/test_evaluation.py
python -m text2sql.agent pilot --verifier
python -m text2sql.evaluation pilot --name pilot_verified
python -m text2sql.evaluation test --name test_verified
```

The third command calls the paid API. It writes `data/runs/pilot_verified/runs.jsonl`, stops at 5 USD unless `--budget` says otherwise, and skips every run that is already in the log. The last two commands call no API.

The test run was made with `python -m text2sql.agent test --verifier --budget 10`. It is done and must not be repeated. The command skips finished runs, so running it again sends nothing.
