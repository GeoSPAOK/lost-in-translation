# Spec 12: Independent semantic evaluation

| | |
|---|---|
| Status | Done on 2026-12-06 for the pilot and the test set. All verdicts are automated: 27 on the pilot and 251 on the test set. The owner validated the sample of 40 test results by accepting every row as drafted. 80 of the 400 test judgements came through the paid API (2.94 USD) |
| Code | `src/text2sql/semantic.py` |
| Tests | `tests/test_semantic.py` |
| Analysis | `notebooks/12_semantic_evaluation.ipynb` |

## Goal

The project retains both research objectives: language-gap reduction through self-correction, and evaluation reliability. This step serves the second one and leaves the first as it is.

Semantic evaluation means checking whether an answer correctly satisfies the question's intended meaning, rather than simply matching a predefined reference answer.

Add a second metric next to the execution accuracy of spec 05. Execution accuracy asks whether a result equals the result of Spider's gold SQL. Semantic accuracy asks whether a result is a true answer to the question on this database. Judges outside the agent decide that from the question, the statements, the gold SQL and the stored records, and they write down their evidence.

The step is beyond the proposal. The owner asked for it on 2026-12-06. It was planned without API credits: the judges are Claude Code agents. For the last 80 judgements of the test set the owner chose the paid API, with the same judge model (rules 26 to 32). Nothing of the earlier experiments is changed. Spider's questions, its gold SQL, the match rule and every earlier score stay as they are, and execution accuracy stays the main metric of the project.

## Why

| Fact from earlier steps | Value |
|---|---|
| Sampled failures with a gold SQL in doubt or an ambiguous question, spec 08 | 29 of 40 |
| Runs that the checked modes lost in the pilot of spec 11 | 8, of which 6 are answers the database supports and the gold SQL does not |
| Right answers lost after an empty result in the test run, spec 06 | 18, where the gold result was empty |

A score against the gold SQL cannot tell a wrong answer from a right answer that the gold SQL does not share. Earlier steps looked at this only for failed runs. That is a biased view: a run that matches a questionable gold SQL was never questioned. This step judges every answer by one rule, the answers that match the gold SQL included.

## Input

| Item | Value |
|---|---|
| Questions | the 20 pilot questions, in their English original |
| Answers | the final statement of every run in the four scored pilot logs: `pilot`, `pilot_verified`, `pilot_verified_opus` and `pilot_checked`, 360 runs in 7 modes |
| Gold SQL | read from `data/benchmark/pilot_en.csv`, never changed |
| Databases and SQL tool | the same as spec 04, read-only |
| Judges | the model `claude-fable-5-2`, which is not the model that wrote the SQL: Claude Code agents, and the API for 80 judgements of the test set |

## Rules

1. **Two metrics, kept apart.** Execution accuracy is computed as in spec 05 and is reported first. Semantic accuracy is reported beside it and never replaces it. No table mixes the two into one number.
2. **Nothing earlier changes.** No benchmark file, log, score file or planned test is edited. The semantic verdicts live in files of their own.
3. **Unit of judgement.** For each question, the statements are grouped by the rows they return on the database. One group is one candidate. The gold SQL is a statement like any other, so its result is a candidate too. Two statements with the same result get the same verdict, in every mode and language. Row order separates two candidates only when a statement of the question sorts its rows.
4. **Every answer is judged.** All final answers of all runs are covered, whether they match the gold SQL or not. No answer is picked by its score.
5. **Blind packets.** A judge receives the schema, the English question and the candidates: each result with up to 3 of the statements that returned it. The judge is not told which candidate holds the gold SQL, which mode, language or log a statement comes from, how many runs gave it, or how Spider's rule scored it.
6. **Two judges.** Each question is judged twice, by two agents that start from nothing and do not see each other's work.
7. **The rubric.** Both judges get the same fixed text. Its rules:

   | Point | Rule |
   |---|---|
   | Readings | Write down every reasonable reading of the question. A reading is reasonable when a careful person could mean it |
   | Rows | Correct means exactly the rows a reasonable reading asks for: none missing and none extra |
   | Columns | Every item the question asks for must be there. A missing item is incorrect. A further column is not, as long as the asked items are there. Where no column is named, a name and an id are both acceptable |
   | Order | The order of rows counts only when the question asks for an order |
   | Repeats | Repeated rows count when they change the meaning. Where the question does not say, a list with repeats and a list without are both acceptable |
   | Stored form | A name or value in the question means the thing in the database, however it is stored: in another letter case or with spaces around it. A statement that finds nothing only because it copied the text of the question has not answered the question |
   | Ties | When the question asks for the one top or bottom thing and several rows tie, one of the tied rows and all of them are both acceptable |
   | No rows | An empty result is correct when the database really holds nothing that the question asks for, shown by a query of the judge |
   | Uncertain | When the question and the data do not allow a decision, the verdict is uncertain. A judge does not guess |

8. **Verdicts.** `correct`: the result is a true answer under a reasonable reading. `incorrect`: it is a true answer under no reasonable reading. `uncertain`: the judge cannot decide. A judge also marks the question as ambiguous when two reasonable readings give different results on this database.
9. **Evidence.** Every verdict needs a reason and at least one SQL query that supports it. The program runs each query again through the read-only SQL tool and stores what it returns. A verdict whose query does not run counts as `uncertain`.
10. **Automated verdict.** When both judges give the same verdict, that is the automated verdict. When they differ, it is `uncertain`.
11. **Uncertain answers.** Semantic accuracy is the share of answers with the verdict `correct`. An uncertain answer is not counted as right. Each table also shows the upper bound, where uncertain answers would count as right.
12. **Ambiguous questions.** A question counts as ambiguous when both judges mark it. Results are shown for all questions and apart for the ambiguous ones.
13. **Runs without a result.** A run whose final statement did not run has given no answer. It is `incorrect` without a judge.
14. **Automated and validated.** Every verdict of this step is automated: two agents of one model made it. A verdict counts as validated only after the owner has judged the same candidate in the review sheet. Every report says how many answers rest on validated verdicts.
15. **Review sheet.** `data/analysis/semantic_review_pilot.csv` holds one row per candidate with the statements, the result, both verdicts, the reasons and the evidence. The owner fills `owner_verdict` with `correct`, `incorrect` or `uncertain` and `reviewed` with `yes`. The code writes the sheet once and never overwrites it, and it suggests nothing in the owner's columns.
16. **No leakage.** The judges see the gold SQL, so their work must never reach the agent. The semantic module is not imported by the agent, the checks or the SQL tool. Judgements are made only for runs that are already logged. No verdict, reason or evidence is ever put into a prompt, a retry note or a lesson.
17. **Meaning of the question.** A Roman Urdu run is judged by the English original, whose meaning its reviewed translation carries.
18. **Fixed before judging.** The rubric was written before the first judgement and has a fingerprint. If the rubric changes, every judgement is made again.
19. **Order of work.** Pilot first. The test set has 200 questions and needs the owner's go, although it costs no API credits. The owner gave it on 2026-12-06, after the pilot. Rules 20 to 25 under Test set were written then, before the first test judgement.

## Output

`src/text2sql/semantic.py`

| Name | Does |
|---|---|
| `candidates(split)` | groups the gold SQL and the final statements of the logs by result, one candidate per group |
| `packets(split)` | writes the blind packets and the brief for the judges once, and later checks that they still match the logs |
| `judgements(split)` | one row per candidate: both verdicts, the evidence run again, the automated verdict and the owner's validation |
| `semantic_scores(split)` | one row per run with both metrics |
| `both_metrics(scores, by)` | execution accuracy and semantic accuracy per group, with the upper bound |
| `planned_tests(scores)` | the planned tests of specs 05 and 06 with the semantic verdict as the outcome |
| `agreement(table)` | how often the two judges agree, with Cohen's kappa |
| `api_judge(split, budget)` | judges every open question through the paid Message Batches API, one fresh conversation each, and stops before the budget is passed |

Files of the pilot.

| File | Content |
|---|---|
| `data/analysis/semantic/pilot/brief.md` | the rubric and the answer format, as the judges read it |
| `data/analysis/semantic/pilot/packets/P01.json` and so on | what the judges saw for each question |
| `data/analysis/semantic/pilot/judge1/` and `judge2/` | the raw judgements, one file per question. Research data: never edited |
| `data/analysis/semantic_review_pilot.csv` | the review sheet of the owner |
| `data/results/semantic_pilot.csv` | one row per run: `correct` of spec 05, the candidate, the automated verdict, the ambiguity and the owner's verdict |

The test set has the same files under `data/analysis/semantic/test/`, with `semantic_review_test.csv` and `semantic_test.csv`. Each split also has `task.md`, the working steps of an agent, and `api/requests.jsonl`, the log of every answer of the API with its tokens and cost. The pilot folder holds `api_check/`, the five judgements of the check of rule 30, which no result reads.

`python -m text2sql.semantic pilot` does the next step that is possible: it writes the packets, reports how many questions each judge has finished, and writes the sheet and the result file when all are judged. `python -m text2sql.semantic query <db_id>` runs one read-only statement from standard input, for the judges.

## Acceptance checks

Each one is an automated test without a model, so the tests cost nothing.

- Statements with the same result form one candidate, the gold SQL included. A statement that fails is no candidate.
- A packet holds no word that tells the gold SQL, a mode, a language or a log apart.
- Packets are written once. A packet that no longer matches the logs is reported.
- Two equal verdicts give that verdict, two different ones give `uncertain`, and a missing judge leaves the candidate open.
- Evidence is run again and stored. A verdict with a query that fails counts as `uncertain`. A judgement with an unknown verdict, without evidence or without a candidate is refused.
- The review sheet is written once, starts with empty owner columns and is never overwritten. An owner verdict is read back.
- Every run gets both metrics. A run without a result is `incorrect`.
- The query command refuses a write.
- The agent, the checks and the SQL tool do not import the semantic module.
- The stored judgements of the pilot are complete, their evidence runs, and they give the saved result file.

## Pilot record

Judged on 2026-12-06 with the brief `1bde86b71ce4`. Each judge worked as two agents of 10 questions, so four agents in all. No API credits were used and no run of the agent was made.

| Fact | Value |
|---|---|
| Questions, results judged and runs covered | 20, 27 and 360 |
| Results where both judges gave the same verdict | 27 of 27: 24 correct, 3 incorrect, none uncertain |
| Evidence queries, and how many ran again | 134, all of them |
| Questions marked ambiguous by both judges | 5: P04, P09, P11, P14 and P18. One judge also marked P06 |
| Results of the gold SQL judged correct | 18 of 20. Not correct: P10 and P20 |
| Verdicts validated by the owner | 0 of 27 |

Both metrics, 40 runs per condition. The first three rows are the modes of the proposal.

| Condition | Execution accuracy | Semantic accuracy |
|---|---|---|
| `single` | 87.5 % | 85.0 % |
| `correction` | 92.5 % | 90.0 % |
| `reflexion` | 92.5 % | 90.0 % |
| `verified` | 85.0 % | 87.5 % |
| `verified_reflexion` | 87.5 % | 87.5 % |
| `verified`, Opus verifier | 90.0 % | 90.0 % |
| `verified_reflexion`, Opus verifier | 92.5 % | 90.0 % |
| `checked` | 87.5 % | 95.0 % |
| `checked_reflexion` | 77.5 % | 100.0 % |
| All 360 runs | 88.1 % | 90.6 % |

The totals are close, but the two metrics disagree on 69 of the 360 runs. 30 runs match the gold SQL and are not judged correct. 39 runs do not match it and are judged correct. 4 runs are wrong by both. The six questions where the metrics differ, with the runs counted right out of 18:

| Question | Execution | Semantic | What the judges found |
|---|---|---|---|
| P04 | 17 | 18 | one run returns the asked column with further columns |
| P06 | 0 | 18 | the gold SQL returns the id twice, so no run can match it. Both name the same student |
| P10 | 14 | 4 | `flights` stores each airport code with a space in front. The gold SQL compares without it and finds no airline, although seven fly from both airports |
| P11 | 15 | 18 | two semesters tie on different students, and one of them has the most enrolment rows |
| P18 | 7 | 18 | "less than any country in Asia" has two readings: less than every one, 5 countries, and less than at least one, 58 countries |
| P20 | 16 | 2 | the same space: the gold SQL lists all 100 airports as without flights, although each has some |

How to read this.

- The drop of the checked modes in spec 11 was an evaluation gap on P10 and P20. That does not make checked feedback the better method. Without these two questions every condition has a semantic accuracy between 94.4 and 100 %, and the modes can no longer be told apart. The decision of spec 11 stands.
- In the three modes of the proposal the language gap by execution is -5, -5 and +5 points, and by the semantic metric 0 in all three. One run is 5 points, so this is a description and no claim.
- On the 5 ambiguous questions execution accuracy is 78.9 % and semantic accuracy 95.6 %. On the other 15 the two are 91.1 and 88.9 %.
- P18 is the closest call, and both judges said so on their own. If "any" may not mean at least one, the result of the gold SQL is incorrect there, and 7 runs leave the semantic metric.
- Twenty questions cannot carry a test. The pilot shows where the two metrics part, not how large the difference is.

## Test set

The owner gave the go on 2026-12-06. This plan was written before the first test judgement. It is not changed after seeing results.

| Item | Value |
|---|---|
| Questions | the 200 test questions, in their English original |
| Answers | the final statement of every run in `test` (1,200 runs, 3 modes) and `test_verified` (800 runs, 2 modes) |
| Results to judge | 251 on 200 questions, the 200 results of the gold SQL included |
| Brief | `1bde86b71ce4`, the brief of the pilot, unchanged |
| Judges | two per question, as in the pilot. Each judge works as 20 agents with 10 questions each, in run order |

Rules 1 to 18 hold as they are. These are added.

20. **Task text.** What an agent is told beside the brief is stored as `task.md` in the folder of the split. It holds the working steps and the limits and no judging rule. The pilot agents got the same steps and limits in their launch message.
21. **Planned tests.** The eleven planned tests of spec 05 and the twelve of spec 06 are run again with the semantic verdict as the outcome: an answer is right when its automated verdict is `correct`. They are run a second time with uncertain answers counted as right. The test is the same exact McNemar test, with the same Holm correction inside each family. The tests on execution accuracy stay as reported in specs 05 and 06.
22. **Agreement of the judges.** It is reported as the share of results with the same verdict and as Cohen's kappa over the three verdicts.
23. **Validation sample.** 40 of the results are drawn at random with the fixed seed, without a look at any verdict, and marked `yes` in the column `sample` of the review sheet. The owner validates these first. The share where the owner agrees with the automated verdict says how far the verdicts can be trusted. Rows validated outside the sample are counted apart.
24. **Reading the result.** Execution accuracy stays the main metric. The semantic metric answers one question: do the findings of specs 05 and 06 hold when an answer is judged by its meaning. Until the owner has validated the sample, every semantic number is reported as automated.
25. **A refused judgement.** A judgement file is never edited. When the program refuses one, the file is kept in a folder `refused/` beside the judge's folder, a fresh agent judges that question again, and the record counts the case.

### Judges through the API

Decided by the owner on 2026-12-06, after 320 of the 400 test judgements were made: the session limit of Claude Code was reached, so the 80 judgements still open are made through the paid Claude API, with a cost limit of 10 USD. The rules below were fixed before the first of them.

26. **Same judge, other route.** The model stays `claude-fable-5-2`, the model of every other judgement, so no question is judged by a weaker or a different judge. The brief is the frozen one, the packet is the stored file, and the tool `query` runs one statement through `run_query` and shows it like the query command. Only the route changes: one fresh conversation per judge and question, with no memory of any other question or judge.
27. **Request.** `JUDGE_REQUEST` holds everything sent beside the packet: the task for the API (`API_TASK`, the working steps of `task.md` reworded for a tool), the brief, the tool, effort `high` and summarized thinking. Its fingerprint is `API_JUDGE_ID`. A change to it means the API judgements are made again.
28. **Cost.** Requests go through the Message Batches API, which costs half the list price (4 and 20 USD per million tokens), and the task and brief are marked for the prompt cache. The program adds up the cost of every answer from its token counts and stops before a round that the budget may not cover. An open judgement stays open and is never guessed.
29. **Rounds.** A judgement takes at most six requests: five rounds of queries and the answer. The answer is the JSON of the brief and nothing else. It is stored as sent. An answer that is not in the format of the brief is kept under `refused/` and the question is judged again in a fresh conversation (rule 25).
30. **Check on the pilot first.** Before any test question, the route is checked on five pilot questions (P06, P10, P14, P18, P20, which hold the three results judged incorrect in the pilot) with one API judge each. The answers go to a folder `api_check/` that no result reads. The check shows whether the route works and what one judgement costs. It is no new pilot of the rubric, and no pilot judgement is replaced.
31. **Effort by cost only.** If the measured cost per judgement times 80 does not fit the budget at effort `high`, the effort is lowered to `medium` and the check is run again. The model is not changed without the owner. No setting is chosen by looking at a verdict of the test set.
32. **Record.** Every answer of the API is logged with its tokens and cost in `api/requests.jsonl` of the split. The log is research data and says which judgements came through the API. The record reports the agreement of the judges apart for questions with an API judgement.

### Test set record

Judged on 2026-12-06 with the brief `1bde86b71ce4`. No run of the agent was made.

| Item | Value |
|---|---|
| Questions, results and runs | 200, 251 and 2,000 |
| Judgements | 400: 320 by Claude Code agents, 80 through the API (request `04eca63dab50`) |
| Same verdict from both judges | 250 of 251 (99.6 %), Cohen's kappa 0.97 |
| Automated verdicts | 231 correct, 18 incorrect, 2 uncertain |
| Evidence queries | 1,319, all run again without a failure |
| Questions marked ambiguous | 21 by both judges, 4 more by one |
| Execution accuracy | 84.2 % (1,683 of 2,000) |
| Semantic accuracy | 96.1 % (1,922 of 2,000), upper bound 96.9 % with the 16 uncertain runs |
| Cost | 2.94 USD: 2.66 for the 80 judgements (162 requests) and 0.27 for the check on the pilot (10 requests) |

Both metrics per mode, 400 runs each, and per language, 1,000 runs each.

| Group | Execution accuracy | Semantic accuracy | Upper bound |
|---|---|---|---|
| single | 86.2 % | 93.8 % | 94.5 % |
| correction | 83.8 % | 96.5 % | 97.0 % |
| reflexion | 82.8 % | 97.0 % | 98.0 % |
| verified | 84.8 % | 95.8 % | 96.8 % |
| verified_reflexion | 83.2 % | 97.5 % | 98.2 % |
| English | 85.0 % | 96.4 % | 97.4 % |
| Roman Urdu | 83.3 % | 95.8 % | 96.4 % |

Where the two metrics differ.

| Runs | Matches the gold SQL | Automated verdict | Count |
|---|---|---|---|
| Right by both | yes | correct | 1,630 |
| Gold match, not a true answer | yes | incorrect | 44 |
| Gold match, uncertain | yes | uncertain | 9 |
| True answer without a gold match | no | correct | 292 |
| Wrong by both | no | incorrect | 18 |
| No gold match, uncertain | no | uncertain | 7 |

- **The gold result.** The judges call the result of the gold SQL a true answer on 184 of 200 questions, incorrect on 15 and uncertain on 1 (T082). Eight of the 15 are `flight_2`, where airport codes and cities are stored with a space around them (T021, T044, T056, T067, T072, T107, T165, T190). One is a letter case (T149). Six are other faults of the gold SQL (T046, T049, T059, T062, T078, T141).
- **The 292 runs.** They sit on 40 questions. For 185 of them the gold result is judged correct as well, so the question allows two answers. For 106 the gold result is judged incorrect, and for 1 it is uncertain.
- **Planned tests (rule 21).** Of the 23 tests none is below 0.05 after the Holm correction: not by execution, not by the semantic verdict and not with uncertain answers counted as right. By the semantic verdict `correction` and `reflexion` lie 2.5 to 3.5 points above `single`, by execution 1.5 to 4.0 points below it. The smallest p values before the correction are 0.031 and 0.039, and 0.34 and 0.39 after it. This is a description and no finding.
- **Language gap.** English minus Roman Urdu is 0.5 to 3.5 points by execution and 0.0 to 1.0 points by the semantic verdict, over the five modes. No gap and no change of the gap is significant under either metric.
- **The one split verdict.** T119-2, with 7 runs: one judge accepts "any" as "at least one", the other does not. The verdict is `uncertain`. T082-1 was left uncertain by both judges.
- **The two routes (rule 32).** A judgement came through the API for 45 questions: for both judges on 35 and for one judge on 10. On their 58 results the judges agree on 58. On the 193 results of the other 155 questions they agree on 192.
- **Check of the API route (rule 30).** One API judge on P06, P10, P14, P18 and P20 gave the verdict of both agents for 10 of 10 results. One judgement cost 0.055 USD on average, so effort `high` was kept (rule 31). On the test set a judgement cost 0.033 USD on average and took two requests, or three for two of them. No answer was refused and none stayed open.
- **Validation sample (rule 23).** 40 results are marked in `semantic_review_test.csv`. Their automated verdicts are 37 correct, 2 incorrect and 1 uncertain. On 2026-12-06 the owner accepted all 40 rows as drafted. The sheet held no mark at that point, so the drafted verdict was typed into `owner_verdict` and `yes` into `reviewed` for these 40 rows on the owner's instruction. No other cell was changed. The agreement is 40 of 40 by construction: the owner accepts the verdicts, they were not judged a second time apart. 335 of the 2,000 runs have a validated result. The other 211 verdicts of the test set and the 27 of the pilot are not validated.

What happened while judging, kept for the record.

- **Batches.** Each judge worked in batches of 10 questions in run order. The agents finished batches 1 to 15 of judge 1 and 1 to 14 of judge 2, and parts of the next ones. Nine agents were stopped by the session limit of Claude Code, two of them with all ten files written. A file was written as soon as its question was judged, so every finished judgement was kept and no question was judged twice.
- **A look into the own folder.** Five of the first ten agents checked the format of their files with a pattern over their whole judge folder. So they saw the question id, the ambiguous mark and the verdict words of other questions of the same judge name, without reasons or evidence. This was after their own ten files were written, and they changed none. From the second wave on, the launch message told an agent to open and list only its own ten files. No agent read the folder of the other judge.
- **Slow query command.** With ten agents at once the query command took 20 to 30 seconds per call, so eight ran at once from then on. Some calls ran longer than the limit of the agent's shell and finished in the background. The agents read their full output before judging.
- **No refused file.** The program accepted all 400 judgement files, so rule 25 was not needed.

## Decisions beyond the proposal

The whole step is beyond the proposal. These are the choices inside it.

- **Results are judged, not statements.** Spider's metric is about the rows a statement returns on this database, and the second metric is about the same thing. Judging rows also makes the verdict equal for every statement with that result, in every mode.
- **The gold SQL is a candidate.** The judges examine it like every other statement, without knowing which one it is. Its verdict then shows how often the reference itself is a true answer.
- **Two judges of another model.** The judges are not the model that wrote the SQL. Two independent verdicts give a measure of how stable a verdict is, and a disagreement becomes `uncertain` and not a coin toss.
- **Evidence is run again by the program.** A reason can be wrong, but a stored query result cannot be invented.
- **The stored form rule.** It decides cases like the airport codes of `flight_2`, which are stored with a space in front. The rule follows what the question means and is written down before judging, so it is applied to the gold SQL and to the agent alike.
- **Uncertain counts as not right.** The metric is then a lower bound, and the upper bound is shown next to it.
- **Claude Code agents as judges.** The owner asked for a step without API credits. The raw judgements are stored, because an agent may answer differently when asked again.
- **The API for the last 80 judgements.** The session limit of Claude Code was reached at 320 of 400. The owner chose the paid API over waiting, with a limit of 10 USD. The judge model was kept, so the route is the only thing that differs, and the batch price kept the cost at 2.94 USD.

## Known limits

- The judges are language models. Their verdicts are automated judgements and not the truth. Until the owner validates them, semantic accuracy is an estimate.
- Both judges are the same model. They can share a mistake, and their agreement overstates how sure a verdict is.
- The test set was judged on two routes. An agent judged ten questions in one session and could run any number of queries. An API judge saw one question and had five rounds of queries. The model and the brief are the same, but the route is tied to the questions: the API judged T148 to T200 for the most part, so a difference between the routes cannot be told from a difference between the questions.
- The rubric was written after the pilot runs of specs 04 to 11 were known. Its rules on the stored form, ties, further columns and readings answer cases seen there. The pilot numbers show how the rubric works on the cases it was written for. A fair test of it needs questions it has not seen.
- The review sheet shows the automated verdicts to the owner. A validation is a check of them, not a judgement made apart. The sample of the test set was accepted as a whole, so its 40 of 40 is no measured accuracy of the judges.
- The test set is not fully new to the rubric either: the 40 sampled failures of spec 08 come from it and were known when the rubric was written.
- The gold SQL of Spider has a style of its own. A judge can guess which candidate holds it, although it is not told.
- The verdict is about the result on this database. A statement that reaches the right rows by a logic that would fail on other data counts as right, as in Spider's metric.
- The rubric decides open points one way: further columns, repeats, ties and the stored form. Another rubric gives other numbers.
- Roman Urdu runs are judged by the English original. A translation that shifts the meaning is not seen here.
- The pilot has 20 questions. It shows how the two metrics differ and where, not how large the difference is on the test set.

## Out of scope

- Any change to Spider's data, the gold SQL, the match rule or an earlier result.
- Feeding a verdict back to the agent in any form.
- A change to the brief after the pilot. The test set is judged with the brief as it is.
- Any paid API run.

## How to run

```powershell
conda activate ai-agents
pytest tests/test_semantic.py
python -m text2sql.semantic pilot
```

```powershell
python -m text2sql.semantic test
```

Neither command calls an API. Each reads the stored judgements and rebuilds its result file, `data/results/semantic_pilot.csv` or `semantic_test.csv`.

```powershell
python -m text2sql.semantic test --api-budget 8
```

This one calls the paid API: it judges every question that a judge has not judged yet and stops before the log of the split holds more than the given USD. All 400 judgements of the test set exist, so it sends nothing now. A new judgement through the API needs the owner's approval.
