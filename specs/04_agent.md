# Spec 04: Agent with three modes

| | |
|---|---|
| Status | implemented |
| Code | `src/text2sql/agent.py` |
| Tests | `tests/test_agent.py` |
| Analysis | `notebooks/04_agent.ipynb` |

## Goal

Build the agent of the proposal. It reads the database schema, asks the model for one SQL statement, runs it through the tool of spec 03 and, in two of its three modes, repairs a failed attempt. Every run is logged in full, so the evaluation of spec 05 can score it without calling the model again.

## Input

| Item | Value |
|---|---|
| Questions | `pilot_en.csv` and `pilot_ur.csv` for development, `test_en.csv` and `test_ur.csv` for the experiment |
| Databases | the 20 Spider dev databases in `data/raw/spider/database/` |
| SQL tool | `run_query`, `result_text` and `schema_text` of spec 03 |
| Model | `claude-sonnet-5-5`, effort `high`, at most 16,000 output tokens per request |
| Price | 2 USD per million input tokens and 10 USD per million output tokens, from the official price list |
| API key | `ANTHROPIC_API_KEY` in the environment or in `.env` |

## Rules

1. **One request shape.** Every request sends the same model, effort, system prompt, tool and token limit, in both languages and in all three modes. Only the messages differ. `temperature` is not sent, because the model rejects it.
2. **Prompt.** The system prompt is in English for both languages. The first user message holds the schema text, then the lessons from memory if there are any, then the question. The question is the only part that changes with the language.
3. **Tool call.** The model answers by calling the tool `run_sql` with one statement. The tool has a strict schema and the model may call it once per response. Every statement counts as the answer, and the tool text and the feedback say so, so the model must not send a statement only to look at the data. A statement is run only when the response ended with that call. A response that was cut short or refused is never run and ends the run with status `no_sql`.
4. **Attempt.** One request that asks for SQL is one attempt. The first attempt that returns rows ends the run. The model is not told how many attempts it has, and it is told not to explore the database. The first attempt is therefore the same request in `single` and `correction`, and in `reflexion` too as long as its memory is empty.
5. **Modes.**

   | Mode | Attempts | Feedback after a failed attempt | Memory |
   |---|---|---|---|
   | `single` | 1 | none | no |
   | `correction` | up to 3 | yes | no |
   | `reflexion` | up to 3 | yes | yes |

6. **Feedback.** After a failed attempt the model receives the result of its statement as a tool result (the error text, marked as an error) and a one-line note. The conversation continues, so the model sees its earlier attempts.
7. **Empty result rule.** After a statement that returns no rows, the model is told so. Sending the same statement again confirms it and ends the run. A different statement is a new attempt.
8. **Missing call.** If the model replies with text and no tool call, the attempt has status `no_sql` and the model is asked for a statement.
9. **Lesson.** In `reflexion` mode, after a question where any attempt did not return rows, one more request asks for a lesson of one short sentence in English. The tool is switched off for that request. A leading label `Lesson:` is removed and the lesson is cut at 400 characters. Nothing else is edited. It can only use what the agent saw: its own statements and their results.
10. **Memory.** Lessons are kept apart for each language and database. A `reflexion` run receives the lessons written earlier for its own language and database, the 10 newest at most, without duplicates. Memory starts empty in every run log, so lessons of the pilot never reach the test run.
11. **Order.** Questions run in the fixed order of the benchmark files. The six conditions of one question run side by side, then the next question starts. All conditions therefore run at the same time of day, and every memory grows in the same fixed order.
12. **Run log.** Every run is one line in `data/runs/<name>/runs.jsonl`, written when the run ends. It holds every attempt with its SQL, status, token counts, seconds and the raw response of the model. The memory is rebuilt from the log, so the log is the only state.
13. **Stop and continue.** A finished run is never repeated. Running the command again continues where the log ends. A budget in USD stops the run before the next question once the cost of the log has reached it. An API error stops the run and leaves the log readable.
14. **Prompt fingerprint.** Every record stores a fingerprint of the system prompt, the tool, the notes and the settings. A log with another fingerprint is refused, so one experiment can never mix two versions of the prompt.
15. **No leakage.** The agent receives the question text and the database, nothing else. The gold SQL is never read by the agent, and lessons come from execution feedback only. Prompts are developed on the pilot set only.

## Output

Functions in `src/text2sql/agent.py`.

| Function | Does |
|---|---|
| `answer(client, question, db_path, mode, lessons)` | answers one question in one mode and returns its attempts, final SQL, final status and lesson |
| `run_benchmark(split, name, budget, limit, workers)` | runs a split in both languages and all modes and appends to the run log |
| `read_runs(name)` | returns the records of a run log |
| `run_cost(record)` | cost of one run in USD at list price |

One record of the run log.

| Field | Content |
|---|---|
| `qid`, `language`, `mode`, `db_id`, `difficulty`, `question` | what was asked, in which condition |
| `lessons_used` | the lessons that were in the prompt |
| `attempts` | list with `sql`, `status`, `error`, `rows`, `truncated`, `sql_seconds`, `llm_seconds`, `input_tokens`, `output_tokens`, `stop_reason` and the raw `response` |
| `lesson` | the new lesson with its text, token counts and raw response, or nothing |
| `sql`, `status` | the final statement and its status |
| `model`, `effort`, `prompt`, `started` | settings, prompt fingerprint and start time in UTC |

The final status is `ok`, `empty`, `error`, `blocked`, `timeout` or `no_sql`. As in spec 03, `ok` means the SQL ran and returned rows, not that the answer is right.

## Acceptance checks

Each one is an automated test. A scripted client stands in for the API, so the tests cost nothing.

- The prompt holds the schema and the question, and lessons only when there are some.
- `single` sends one request, whatever the result.
- `correction` sends the error back, stops at the first result with rows and gives up after three attempts.
- An empty result is confirmed by the same statement and replaced by a different one.
- A reply without a tool call is asked again. A cut or refused response is never run.
- `reflexion` writes one lesson after a failure and none after a clean first attempt.
- Every request carries the same fixed settings and no `temperature`.
- A full run logs every condition once, in order. A lesson reaches only later `reflexion` runs of the same language and database.
- No request contains the gold SQL.
- A stopped run continues with the same memory, a budget stops a run, and a log with another prompt fingerprint is refused.

## Pilot record

Run on 2026-12-04 with `python -m text2sql.agent pilot`: 20 questions, 2 languages, 3 modes. The numbers come from `data/runs/pilot/runs.jsonl` and are shown in the notebook.

| Item | Value |
|---|---|
| Runs | 120 |
| Requests sent | 139: 133 for SQL and 6 for a lesson |
| First statements with rows | 102 of 120, 51 per language |
| First statements with no rows | 18 of 120, 9 per language, on P10, P13 and P14 |
| Statements with an SQL error | 0 |
| Runs with a retry | 12 of the 80 runs that may retry |
| Lessons written | 6, used in the prompt of 4 later runs |
| Responses cut short or refused | 0 |
| Time per run | 2.9 seconds on average |
| Cost | 0.64 USD, about half a cent per run |
| Estimate for the 1,200 test runs | about 6.4 USD by straight scaling |

The prompt was changed twice on the pilot set. Each version ran the whole pilot, and all three logs are kept.

| Log | Fingerprint | Cost | What changed |
|---|---|---|---|
| `pilot_v1` | `d6562c9514b1` | 0.61 USD | first version |
| `pilot_v2` | `0050e25556a4` | 0.62 USD | new rule: return the name of a thing, not its id or code. Lesson request asks for one short sentence without a label |
| `pilot` | `d23d9e11970b` | 0.64 USD | tool text and feedback say that every statement counts as the answer. In `pilot_v2` one run had ended on a statement that only looked at the data |

The prompt is frozen at `d23d9e11970b`. The test run must use this fingerprint.

## Test run record

Run once on 2026-12-04 with `python -m text2sql.agent test`, after the owner approved the cost. The log is `data/runs/test/runs.jsonl`. These numbers describe behaviour only. Accuracy is scored in spec 05.

| Item | Value |
|---|---|
| Runs | 1,200, every condition once, in the fixed order |
| Prompt fingerprint | `d23d9e11970b` in every run |
| Requests sent | 1,245: 1,233 for SQL and 12 for a lesson |
| Statements with an SQL error | 0 |
| First statements with no rows | 52 of 1,200, 26 per language |
| Runs with a retry | 32 of the 800 runs that may retry |
| Lessons written | 12, 6 per language |
| Runs with a lesson in the prompt | 64, with 2 lessons at most |
| Responses cut short or refused | 0 |
| Cost | 5.20 USD |

## Decisions beyond the proposal

The proposal describes the loop in three sentences. These choices fill the gaps and belong in the report.

- Rule 3: the SQL arrives through a tool call with a strict schema, not as free text that has to be parsed. Every statement is an answer, so the model cannot look around in the data first.
- The system prompt holds one rule that was learned on the pilot set: when a question names no column, return the name of the thing, not its id or code.
- Rule 4: the model does not know its number of attempts. The first attempt of `single` and of `correction` is then the same request, so the difference between their first attempts is a direct measure of run-to-run noise.
- Rule 7: an empty result is confirmed by repeating the statement.
- Rule 9: one lesson per question, written after the last attempt, when the model has seen both the failure and its outcome. A question counts as failed when any attempt did not return rows, the same signal that triggers a retry.
- Rule 10: at most 10 lessons per prompt.
- Rule 11: the six conditions of a question run side by side.
- Rules 12 to 14: the run log, the budget and the prompt fingerprint.
- A short summary of the model's reasoning is requested and logged with every response. It changes neither the answer nor the price, and it helps the error analysis.
- Prompt caching is not used. Prompts are short, the saving would be a few cents, and token counts stay easy to compare.
- No fallback model. The API can pass a refused request to another model, which would break the rule of one pinned model. A refusal is logged as `no_sql` instead.
- The loop runs in this project's own code and not on a hosted agent service, because the loop itself is what the experiment varies.

## Known limits

- Outputs are not deterministic. `temperature` cannot be set, so two runs of the same request can differ.
- `llm_seconds` includes the network and any automatic retry of the client. Latency compares conditions that ran side by side on one machine.
- The schema text has no sample rows and the model cannot explore the database, so a value written differently in the data can only be found through the empty result rule.
- A lesson written after a confirmed empty result may say little about the database. Lessons are not checked, so one can be poor advice.
- The model knows the Spider benchmark. In the pilot, 21 of 55 logged reasoning summaries name it, in both languages. Part of the accuracy may therefore come from memory and not from reading the question. This limit belongs in the report.
- The pilot had no SQL error at all, so its retries came from empty results only. The gain from self-correction may be small with this model.

## Out of scope

- Scoring a run against the gold result, and every accuracy figure (spec 05).
- Any analysis of the test run. The 1,200 runs are logged (see the test run record) and are analysed in spec 05.
- The spelling variant questions and the demo app.

## How to run

```powershell
conda activate ai-agents
pytest tests/test_agent.py
python -m text2sql.agent pilot
```

The last command calls the paid API. It stops at 5 USD unless `--budget` says otherwise, and it skips every run that is already in the log.
