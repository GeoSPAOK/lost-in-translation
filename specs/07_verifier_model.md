# Spec 07: Another model as verifier

| | |
|---|---|
| Status | done on 2026-12-06 with a pilot and a replay check. The owner decided against a test run |
| Code | `src/text2sql/agent.py`, `src/text2sql/replay.py`, `src/text2sql/config.py` |
| Tests | `tests/test_agent.py` |
| Analysis | `notebooks/07_verifier_model.ipynb` |

## Goal

In spec 06 the verifier was the same model as the generator, and it agreed with almost everything the generator wrote. This step asks one question: does a stronger model see more? The generator stays `claude-sonnet-5-5`. The verifier becomes `claude-opus-5-5`. Nothing else changes.

The step starts on the 20 pilot questions. A run on the 200 test questions needs a new approval by the owner.

Every earlier log and result stays as it is. A negative result is a result: the aim is to find out whether self-correction helps, not to search for a variant that wins.

## Why

| Fact from the test run of spec 06 | Value |
|---|---|
| Statements the verifier accepted | 784 of 794 |
| Wrong first statements it rejected | 4 of 117, all on one question |
| Right first statements it rejected | 6 of 652 |
| Seeded mistakes it rejected in the pilot check | 28 of 28 |

The verifier can see a clear mistake, but it missed the mistakes the generator really made. Spec 06 names the likely reason as a limit: the verifier is the model that wrote the statement, so it can share its blind spots. A verifier from a stronger model is the direct test of that reason. Spec 06 left it out of scope because it mixes two things, a second look and a better model. Here that mix is the question, and the comparison with spec 06 separates the two: both verifiers give a second look, only the model differs.

## Input

| Item | Value |
|---|---|
| Questions, databases and SQL tool | the same as in specs 04 and 06 |
| Generator | unchanged: `claude-sonnet-5-5`, effort `high`, fingerprint `d23d9e11970b` |
| Verifier prompt, verdict tool, objection note and lesson request | unchanged, as frozen in spec 06 |
| Verifier model | `claude-opus-5-5`, effort `high`, at most 16,000 output tokens |
| List prices, USD per million tokens | `claude-sonnet-5-5` 2 for input and 10 for output, `claude-opus-5-5` 4 and 20 |

Checked in the Anthropic documentation on 2026-12-05: the model ID, the prices, that `claude-opus-5-5` accepts adaptive thinking, `effort` and strict tools, and that its default effort is `medium`. The request therefore states effort `high`, as every other request of the project does.

## Rules

1. **Same modes, same rules.** The runs use the two modes of spec 06, `verified` and `verified_reflexion`, and every rule of spec 06 stays in force.
2. **One change.** The verifier request names `claude-opus-5-5` as its model. Its system prompt, its tool and its settings are those of spec 06.
3. **Generator untouched.** Every request for SQL and every lesson still goes to `claude-sonnet-5-5` with the request of spec 04.
4. **Frozen prompt.** The verifier prompt is not rewritten for the new model. A prompt tuned for it would be a second change, and the comparison would no longer show the model alone.
5. **Own log.** The verifier fingerprint covers the model, so these runs get a new stamp and a folder of their own, `pilot_verified_opus`. A log of another verifier is refused.
6. **Cost.** Every request is priced by the model that answered it.
7. **Pilot stage.** Two checks, the same as in spec 06. The pilot run: 20 questions, 2 languages, 2 modes. The seeded check: the 14 hand-made wrong statements of spec 06, each judged once per language.
8. **Reading the pilot.** The pilot is small, so it gives no test of significance. It shows three things: whether the verifier works with this model, how often it objects to right and to wrong statements, and what a run costs.
9. **Test run.** Only after the owner has seen the pilot and approved the cost. The verifier prompt and these rules stay frozen for it.

## Planned tests for a test run

Fixed now, before any test run with this verifier exists. Each is McNemar's exact test on the same 200 questions, two-sided, with the Holm correction over the ten tests. The same-model verifier and the single attempt are read from the saved scores.

| Question | Test | Count |
|---|---|---|
| Is there a language gap with the stronger verifier? | English minus Roman Urdu in each of the two modes | 2 |
| Does the stronger verifier beat the same-model verifier? | this verifier minus the verifier of spec 06, in each mode and language | 4 |
| Does it beat a single attempt? | `verified` minus `single`, in each language | 2 |
| Does the gap shrink? | gap in `single` minus gap in each of the two modes | 2 |

The control, the effect inside a run and the verifier quality are reported as in spec 06.

## Output

| Name | Change |
|---|---|
| `PRICES` in `config.py` | list price of each model that may answer a request |
| `verifier_id(request)` | fingerprint of a verifier request. Without an argument it gives the frozen `VERIFIER_ID` of spec 06 |
| `verify(..., request)` and `answer(..., verifier_request)` | the verifier request to send, by default the one of spec 06 |
| `run_benchmark(..., verifier_model)` | runs the two verifier modes with another verifier model |
| `ask` | every log entry now names the model of its request |
| `run_cost(record)` | prices each request by its model |
| `replay(model, name)` in `replay.py` | the replay check: logged first statements judged by another verifier model |

Command line: `python -m text2sql.agent pilot --verifier-model claude-opus-5-5 --name pilot_verified_opus`.

## Acceptance checks

Automated tests with a scripted client, so they cost nothing.

- With a verifier model, only the verifier requests name that model. Every request for SQL and every lesson request still names `claude-sonnet-5-5`.
- The verifier request differs from the one of spec 06 in its model and in nothing else.
- The stamp of the log differs from the stamp of spec 06, and the two logs refuse each other.
- A verdict is priced with the price of the verifier model, a statement with the price of the generator.
- A model without a list price is refused before any request is sent.
- Both frozen fingerprints are unchanged: `d23d9e11970b` and `09f096fa063b`.
- The saved scores of the earlier runs can still be rebuilt exactly.
- The replay sends every wrong first statement and as many right ones per language, each once, with the verdict request of spec 06 and no gold SQL. A second call sends nothing, and a log of another verifier is refused.

## Pilot record

Run on 2026-12-05. Both checks used the verifier fingerprint `28069ad4b214`: the request of spec 06 with `claude-opus-5-5` as its model.

**Seeded check.** The verifier rejected 28 of 28 hand-made wrong statements, 14 in each language, and named the fault each time. The verifier of spec 06 also rejected 28 of 28. The table is `data/results/seeded_verdicts_opus.csv` (0.28 USD).

**Pilot run.** Made with the third command of the section How to run. The log is `data/runs/pilot_verified_opus/runs.jsonl`, the scores are `data/results/pilot_verified_opus_scores.csv`. The right column repeats the final pilot of spec 06.

| Item | Opus 5.5 as verifier | Sonnet 5.5 as verifier |
|---|---|---|
| Runs | 80 | 80 |
| Requests sent | 172: 93 for SQL, 72 for a verdict, 7 for a lesson | 172: 94, 72 and 6 |
| Model of the SQL and lesson requests | `claude-sonnet-5-5` | `claude-sonnet-5-5` |
| Model of the verdicts | `claude-opus-5-5` | `claude-sonnet-5-5` |
| Verdicts | 72 accept, 0 reject | 70 accept, 2 reject |
| First statements with rows | 67, every one accepted | 68, every one accepted |
| Of these, wrong by the gold result | 7, on P06, P11 and P18 | 9, on the same questions |
| Answers fixed and broken inside a run | 5 and 0 | 2 and 0 |
| Right answers of 20, `verified` | 19 in English, 17 in Roman Urdu | 17 and 17 |
| Right answers of 20, `verified_reflexion` | 19 and 18 | 18 and 17 |
| Time per run | 6.4 seconds | 5.2 seconds |
| Cost per run | 1.61 cents | 1.06 cents |
| Cost of the pilot run | 1.29 USD | 0.85 USD |

What the pilot shows.

- The setup works. Every verdict came from `claude-opus-5-5` and every SQL statement and lesson from `claude-sonnet-5-5`. No response was cut short or refused, and no verdict was missing.
- The stronger verifier objected to nothing in the pilot run. It accepted the 7 wrong first statements, which are wrong for reasons that cannot be seen from the question, as in spec 06.
- One real difference: P14. The verifier of spec 06 rejected the repaired statement in 2 of 4 runs, against its own prompt. This verifier accepted it in all 4. That explains 2 of the 4 additional right answers.
- The other 2 come from P18, where the generator happened to write another first statement in English this time. That is noise of the generator, not an effect of the verifier.
- So the pilot gives no sign that the stronger model objects more often, and it cannot show whether it catches real mistakes, because the pilot holds none that a verifier could catch. Only the test questions can show that.

Cost of the pilot stage: 1.57 USD. Estimate for the 800 test runs: 11 to 13 USD. The lower figure assumes that the test questions cost less per run than the pilot questions, as they did in spec 06.

## Replay check

Approved by the owner on 2026-12-05, after the pilot and in place of an immediate test run. The pilot could not show whether the stronger verifier catches real mistakes. The test run of spec 06 holds such mistakes, with a verdict of the same-model verifier on each. The replay check sends a sample of those logged statements to the stronger verifier. No SQL is generated and no agent run is made.

1. **Population.** The 769 first statements of `data/runs/test_verified/runs.jsonl` that returned rows and got a verdict in spec 06.
2. **Sample.** Every one of the 117 statements that does not match the gold result. For each language, the same number of matching statements, drawn at random with seed 42: 55 in English and 62 in Roman Urdu. 234 statements in all.
3. **Request.** Each statement is sent once to `verify` with `claude-opus-5-5`. The message is the one the verifier of spec 06 received for it: schema, question, statement and result. The sample was chosen with the gold match, but no request holds it or the gold SQL.
4. **Log.** `data/runs/replay_opus/verdicts.jsonl`, one line per verdict with the raw response. A stopped replay continues where it ended. The table `data/results/replay_opus_verdicts.csv` puts each new verdict next to the logged verdict of spec 06 and the gold match of the statement.
5. **Reported.** How many of the 117 wrong statements each verifier rejects (spec 06: 4), how many of the 117 right ones, both by language, the paired counts, and the number of different questions behind the rejections. McNemar's exact test on the paired verdicts of the wrong statements is given as a guide only, because one question appears up to four times and its statements are not independent.
6. **Limits of the check.** It measures what the verifier says, not what the generator does with an objection, so it gives no accuracy. A rejected wrong statement is not yet a fixed answer. The verdicts of spec 06 are one draw from a model that is not deterministic.
7. **After it.** The owner decides on the test run with the result in hand. The ten planned tests above stay as they are.

Command: `python -m text2sql.replay claude-opus-5-5 --name replay_opus --budget 3`. It calls the paid API. Run again, it sends nothing and rebuilds the table.

### Replay record

Run on 2026-12-05 (log time, UTC) with the command above. 234 verdicts, every one from `claude-opus-5-5` with the stamp `d23d9e11970b+28069ad4b214`, none cut short or refused. Every replayed request counted the same number of input tokens as the logged verdict request of spec 06, as expected when both verifiers read the same text. Cost: 2.77 USD, 1.18 cents per verdict (1,755 input and 241 output tokens, 3.8 seconds).

| First statements | Count | Rejected by Sonnet 5.5 in spec 06 | Rejected by Opus 5.5 in the replay |
|---|---|---|---|
| Wrong by the gold result | 117 | 4 | 9 |
| of these in English | 55 | 2 | 3 |
| of these in Roman Urdu | 62 | 2 | 6 |
| Right by the gold result | 117 | 2 | 2 |
| of these in English | 55 | 0 | 0 |
| of these in Roman Urdu | 62 | 2 | 2 |

Paired on the 117 wrong statements: both verifiers rejected 4, only Opus 5.5 rejected 5, only Sonnet 5.5 rejected 0, both accepted 108. McNemar's exact test gives p = 0.063, as a guide only (rule 5). On the 117 right statements the two verifiers gave the same verdict every time.

The 117 wrong statements belong to 39 questions. Sonnet 5.5 objected on 1 of them (T068), Opus 5.5 on 5:

| Question | Wrong statements | Rejected by Opus 5.5 | Its objection | Gold SQL agrees |
|---|---|---|---|---|
| T068 | 4 | 4 | the rows are per channel, not per country | yes, as in spec 06 |
| T106 | 2, both Roman Urdu | 2 | the highest rank is the smallest number, so `MIN` and not `MAX` | yes |
| T181 | 1, Roman Urdu | 1 | the column holds `France`, not `French` | yes |
| T004 | 2 | 1, Roman Urdu | models are counted after a join that drops some | yes |
| T200 | 3 | 1, English | the join uses the liked student, not the one who likes | yes |

What the replay shows.

- The stronger verifier sees more: 9 of 117 wrong statements against 4, on 5 questions against 1. Every new objection names the fault that the gold SQL confirms.
- It is no more severe with right statements: 2 of 117, the same two as the verifier of spec 06 (T035 and T083, both Roman Urdu).
- It still accepts 108 of the 117 wrong statements, 92 %. Most of them are wrong in a way that neither verifier can see from the question, the schema and the rows.
- 4 of the 5 new rejections are on Roman Urdu statements. T106, T181 and T004 are three of the seven questions behind the language gap of 3.5 points in `verified`.
- A rejection is not certain: on T004 and T200 it rejected one of the wrong statements and accepted the others on the same question.
- What this means for a test run: the new rejections touch 5 of 800 runs. If the generator repaired every one, the largest change in one condition would be 3 right answers of 200 (Roman Urdu, `verified`: 166 to 169). A test run of 200 questions cannot show a change of that size as significant: even 3 answers gained and none lost give p = 0.25 in McNemar's exact test. This is an upper bound read from old first statements, not a forecast: a new run writes new first statements.

Cost of the replay check: 2.77 USD. Spec 07 so far: 4.34 USD. Measured estimate for the 800 test runs: about 13 USD (3.4 USD for the generator as in spec 06, and about 794 verdicts at 1.18 cents).

## Outcome

On 2026-12-06 the owner read the replay record and decided to stop here. No test run was made with this verifier, so the ten planned tests above were not run and this step gives no new accuracy figure.

The finding of the step: a stronger model as verifier sees a little more of the generator's real mistakes (9 of 117 against 4), is no more severe with right statements (2 of 117 for both), and still accepts 92 percent of the wrong ones. Together with spec 06 this is a negative result, and it stands: a second look at the statement and its rows, by the same model or by a stronger one, did not show a way to raise accuracy or to close the language gap. A test run with this verifier stays possible later. It needs a new approval by the owner.

## Decisions beyond the proposal

- The whole step is beyond the proposal, which fixes one model for every condition. A second model appears only as the verifier and only in these runs. This belongs in the report as a deviation.
- The verifier is Claude Opus 5.5, as the owner asked. It is a stronger model of the same family, so the project still uses no other provider.
- Rule 4: the prompt of spec 06 is kept word for word.
- Effort `high` for the verifier too, so that the two verifiers differ in the model only.

## Known limits

- A gain could come from the stronger model alone and not from the second look. A run with `claude-opus-5-5` as the generator would be needed to tell, and it is not planned.
- The two models come from one family and may share blind spots.
- The verifier prompt was written and checked with `claude-sonnet-5-5`. It may suit the other model less well.
- The stronger verifier costs twice the list price per token.
- 20 pilot questions cannot show a difference in accuracy. The first statements of the pilot held no mistake that the verifier of spec 06 could have caught.
- Like spec 06, this step was designed after earlier results were known.

## Out of scope

- Any change to the generator, to the prompts or to the earlier experiments.
- `claude-opus-5-5` as the generator, and verifiers from other providers.

## How to run

```powershell
conda activate ai-agents
pytest tests/test_agent.py
python -m text2sql.agent pilot --verifier-model claude-opus-5-5 --name pilot_verified_opus
python -m text2sql.evaluation pilot --name pilot_verified_opus
python -m text2sql.replay claude-opus-5-5 --name replay_opus --budget 3
```

The third command calls the paid API and stops at 5 USD unless `--budget` says otherwise. The fourth calls no API. The last is the replay check: it called the paid API once, and now that its log is complete it sends nothing and only rebuilds its table.
