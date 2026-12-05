# Lost in Translation

Research question: does self-correction close the low-resource language gap in Text-to-SQL LLM agents?
Source of truth: `Lost in Translation - MLTA 2026 Project Proposal.pdf` in this folder.

## Objective

Investigate whether self-correction and Reflexion memory reduce the Text-to-SQL accuracy gap between English and Roman Urdu.

## Environment and Stack

- Windows, PowerShell and VS Code.
- Existing Conda environment: `ai-agents`.
- Python, Anthropic SDK, Claude API, SQLite, Pandas, SciPy, pytest and Streamlit.
- LLM: Claude Sonnet 5.5, model ID `claude-sonnet-5-5`, effort `high`, for every experimental condition.
- API key lives in `.env` as `ANTHROPIC_API_KEY`. The file is git ignored and must never be committed or printed.
- No Mistral, Gemini, Google ADK or Agents CLI unless explicitly requested.

## Project Layout

- `specs/`: one spec per step, approved before code. Done so far: 01 data selection, 02 translation, 03 SQL tool, 04 agent, 05 evaluation, 06 verifier.
- `src/text2sql/`: all logic. Tests and notebooks import from here, notebooks hold no core logic.
- Every SQL statement runs through `text2sql.db.run_query`, never through a raw `sqlite3` connection. Its status `ok` means the SQL ran, not that the answer is right.
- `tests/`: pytest suite, run with `pytest`.
- `notebooks/`: one analysis notebook per spec, kernel `Python (ai-agents)`. Keep each one short: about five sections that end with a final summary, and few stored outputs. The closing notes are titled `Points for Reference`.
- `data/benchmark/`: frozen benchmark files. `test_en.csv` holds the 200 test questions in fixed run order `T001` to `T200`, `pilot_en.csv` the 20 pilot questions. `test_ur.csv` and `pilot_ur.csv` are their Roman Urdu twins: same rows and order, only `question` differs.
- `data/translation/`: `draft_ur.csv` holds the frozen LLM drafts and is never edited. `review_owner.csv` and `review_second.csv` hold human judgements and must never be overwritten. An LLM may type in corrections a reviewer dictates, but never decides a row itself. Both reviews are complete. After any change to a review sheet, run `python -m text2sql.translation` to rebuild the Roman Urdu files.
- `data/raw/`: downloaded Spider files, git ignored. Rebuild with `python -m text2sql.selection`.
- `data/runs/`: run logs of the agent, one folder per run with a `runs.jsonl` inside. Logs are research data: never edit or delete a line. `pilot` is the pilot run of the final prompt (fingerprint `d23d9e11970b`), `pilot_v1` and `pilot_v2` are the pilot runs of the two earlier prompt versions. `test_verified` and `pilot_verified` hold the runs of the two verifier modes of spec 06 (stamp `d23d9e11970b+09f096fa063b`), `pilot_verified_v1` and `pilot_verified_v2` the pilots of the two earlier verifier versions.
- Every model request goes through `text2sql.agent.ask` with the fixed `REQUEST` settings. A change to the prompt, the tool or a setting changes the prompt fingerprint, and then the pilot must be run again under a new name. The verifier of spec 06 has its own request `VERIFIER_REQUEST` and fingerprint `VERIFIER_ID`. Its modes live in `VERIFIER_MODES`, never in `MODES`, because `MODES` is part of the first fingerprint.
- `python -m text2sql.agent pilot` and `test` call the paid API. The test run is done: `data/runs/test/runs.jsonl` holds the 1,200 runs of 2026-12-04 (5.20 USD). Never run it again and never change the prompt now, the log is the experiment. The same holds for `--verifier`: `data/runs/test_verified/runs.jsonl` holds the 800 verifier runs of 2026-12-05 (7.47 USD), and the verifier prompt is frozen at fingerprint `09f096fa063b`.
- `data/results/`: `test_scores.csv` and `pilot_scores.csv`, one row per run, rebuilt with `python -m text2sql.evaluation test` or `pilot` (no API). `test_verified_scores.csv` and `pilot_verified_scores.csv` are the scores of the verifier modes, rebuilt with `--name test_verified` or `--name pilot_verified`. `seeded_verdicts.csv` and `seeded_verdicts_v2.csv` hold the seeded check of the verifier and are not agent runs. Scoring goes through `text2sql.evaluation` only. The match rule, the eleven planned tests of spec 05 and the twelve of spec 06 are fixed: do not change them after seeing results.
- Develop and check prompts on the pilot set only, never on the test set.

## Development Rules

- Follow spec-driven development and Agentic AI best practices.
- Use the `text-to-sql-agent` skill when relevant.
- Write simple, modular, readable Python code.
- Keep functions few, clean and reusable. Do not add a function for every small step.
- Keep comments to one line, written the way a careful engineer would write them.
- Never use em dashes in code, comments, docs or any other text.
- Explain every implementation in beginner-friendly language.
- Verify dependencies and technical facts against official documentation.
- Protect API keys using environment variables.
- Preserve research methodology and prevent data leakage.
- Test and validate every implementation.
- Never fabricate experimental results.
- Obtain approval before expensive API experiments.

## Research Requirements

Preserve the proposal's 200 Spider questions, two languages, three experimental modes, 1,200 runs and evaluation methodology. Replace Mistral with Claude API.

- Data: 200 Spider dev questions, 50 per difficulty level. An LLM drafts the Roman Urdu version and a native speaker corrects every one. The project owner corrects all 200 and a second native speaker checks a sample of about 50 for an agreement figure.
- Modes: single attempt, self-correction (maximum three attempts), self-correction with Reflexion memory (one-sentence lesson per failure, reused on the same database).
- Memory rule: Reflexion lessons are stored separately per language and database, and questions run in one fixed order.
- Empty result rule: the model is told the result was empty and may fix the query or confirm the same one.
- Main metric: execution accuracy. Also language gap per mode, self-correction gain, valid SQL rate, attempts, tokens and latency by difficulty.
- Settings: `claude-sonnet-5-5` rejects `temperature` (HTTP 400, checked 2026-12-03), so the proposal's temperature 0 cannot be sent. Every run uses effort `high`, a pinned model ID, one fixed prompt and full logs of every raw response. Fixed effort keeps conditions equal but does not make outputs deterministic. Report this as a deviation.
- Statistics: McNemar's test on paired results, p < 0.05.
- Analysis: 40 failures labelled by cause. 20 questions rewritten with spelling variants, run in all three modes (60 extra runs outside the 1,200).
- Demo: chat app on a synthetic shop database, validated with 10 to 20 Roman Urdu shop questions.
- Follow-up beyond the proposal (spec 06, asked for by the owner on 2026-12-05): two more modes, `verified` and `verified_reflexion`. A verifier, the same model in a fresh conversation, reads the question, the schema, the SQL and its rows without the gold SQL, and accepts the answer or sends an objection. 800 extra runs outside the 1,200. The first experiment stays untouched.
