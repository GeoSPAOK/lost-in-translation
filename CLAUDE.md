# Lost in Translation

Research question: does self-correction close the low-resource language gap in Text-to-SQL LLM agents?
Source of truth: `Lost in Translation - MLTA 2026 Project Proposal.pdf` in this folder.

## Objective

Investigate whether self-correction and Reflexion memory reduce the Text-to-SQL accuracy gap between English and Roman Urdu.

## Environment and Stack

- Windows, PowerShell and VS Code.
- Existing Conda environment: `ai-agents`.
- Python, Anthropic SDK, Claude API, SQLite, Pandas, SciPy, pytest and Streamlit.
- LLM: Claude Sonnet 5.5, model ID `claude-sonnet-5-5`, effort `high`, for every experimental condition. One exception: spec 07 uses `claude-opus-5-5` as the verifier, never as the generator.
- API key lives in `.env` as `ANTHROPIC_API_KEY`. The file is git ignored and must never be committed or printed.
- No Mistral, Gemini, Google ADK or Agents CLI unless explicitly requested.

## Project Layout

- `specs/`: one spec per step, approved before code. Done so far: 01 data selection, 02 translation, 03 SQL tool, 04 agent, 05 evaluation, 06 verifier. Spec 07, another model as verifier, is done with a pilot and a replay check: the owner decided on 2026-12-06 against a test run. Specs 08 error analysis, 09 spelling variants and 10 demo are done: on 2026-12-06 the owner accepted every row of the three review sheets as drafted, and the two paid runs were made. Spec 11, checked feedback, is closed as a negative pilot result: on 2026-12-06 the owner decided to keep the self-correction of spec 04 and Spider's official gold SQL, and against a test run.
- `src/text2sql/`: all logic. Tests and notebooks import from here, notebooks hold no core logic.
- Every SQL statement runs through `text2sql.db.run_query`, never through a raw `sqlite3` connection. Its status `ok` means the SQL ran, not that the answer is right.
- `tests/`: pytest suite, run with `pytest`.
- `notebooks/`: one analysis notebook per spec, kernel `Python (ai-agents)`. Keep each one short: about five sections that end with a final summary, and few stored outputs. The closing notes are titled `Points for Reference`.
- `data/benchmark/`: frozen benchmark files. `test_en.csv` holds the 200 test questions in fixed run order `T001` to `T200`, `pilot_en.csv` the 20 pilot questions. `test_ur.csv` and `pilot_ur.csv` are their Roman Urdu twins: same rows and order, only `question` differs. `variants_en.csv`, `variants_ur.csv` and `variants_urv.csv` hold the 20 questions of spec 09: English, the original Roman Urdu spelling and the variant spelling.
- `data/translation/`: `draft_ur.csv` holds the frozen LLM drafts and is never edited. `review_owner.csv` and `review_second.csv` hold human judgements and must never be overwritten. An LLM may type in corrections a reviewer dictates, but never decides a row itself. Both reviews are complete. After any change to a review sheet, run `python -m text2sql.translation` to rebuild the Roman Urdu files. Spec 09 follows the same rule: `draft_variants.csv` holds the frozen drafted spelling variants, `review_variants.csv` the owner's review, which is complete and never overwritten, and `python -m text2sql.variants` rebuilds the three `variants_*.csv` files.
- `data/analysis/`: spec 08. `failure_suggestions.csv` holds the frozen causes an LLM suggested for the 40 sampled failures and is never edited. `failure_labels.csv` holds the owner's labels and must never be overwritten: only the owner decides a row. The 40 labels are complete, and `python -m text2sql.analysis` rebuilds `data/results/failure_causes.csv` from them (no API). Spec 11 adds `gold_review_test.csv` (44 questions) and `gold_review_pilot.csv` (7 questions): each lists the questions a logged run got wrong, with the gold SQL and the agent's statement side by side. Only the owner fills `gold_verdict` (`right`, `wrong` or `ambiguous`) and `reviewed`. No model suggests a verdict, the sheets are never overwritten, and `python -m text2sql.analysis --gold` counts the verdicts (no API). The review is not pursued: the sheets stay as evidence, their verdicts are optional and feed no result. No gold SQL is ever corrected, replaced or excluded.
- `data/demo/`: spec 10. `shop_questions.csv` holds the 16 reviewed shop questions with gold SQL and is never overwritten. `shop_en.csv` and `shop_ur.csv` are the split built from it. The shop database under `data/demo/database/` is git ignored and rebuilt by `python -m text2sql.shop`. The chat page is `app.py`, started with `streamlit run app.py`. It can be hosted on Streamlit Community Cloud (spec 10, Hosting): there the key, the optional `APP_PASSWORD` and the limits `QUESTIONS_PER_VISIT` and `QUESTIONS_PER_DAY` come from the secrets of the app, never from the repository. `.streamlit/secrets.toml` is git ignored and must never be committed, and only the owner pastes the key.
- `data/raw/`: downloaded Spider files, git ignored. Rebuild with `python -m text2sql.selection`.
- `data/runs/`: run logs of the agent, one folder per run with a `runs.jsonl` inside. Logs are research data: never edit or delete a line. `pilot` is the pilot run of the final prompt (fingerprint `d23d9e11970b`), `pilot_v1` and `pilot_v2` are the pilot runs of the two earlier prompt versions. `test_verified` and `pilot_verified` hold the runs of the two verifier modes of spec 06 (stamp `d23d9e11970b+09f096fa063b`), `pilot_verified_v1` and `pilot_verified_v2` the pilots of the two earlier verifier versions. `pilot_verified_opus` is the pilot of spec 07 with `claude-opus-5-5` as verifier (stamp `d23d9e11970b+28069ad4b214`), made with `--verifier-model claude-opus-5-5 --name pilot_verified_opus`. `replay_opus/verdicts.jsonl` is not an agent run: it holds the 234 verdicts of the replay check of spec 07 (2.77 USD), made with `python -m text2sql.replay claude-opus-5-5 --name replay_opus`, which calls the paid API under any new name. `variants` holds the 120 runs of spec 09 of 2026-12-06 (0.49 USD): its two languages are `ur`, the original spelling, and `urv`, the variant. `shop` holds the 48 validation runs of spec 10 of 2026-12-06 (0.16 USD), all in `ur`, with its benchmark files under `data/demo/`. Both carry the fingerprint `d23d9e11970b`. `pilot_checked` holds the 80 pilot runs of spec 11 of 2026-12-06 (0.46 USD, stamp `d23d9e11970b+07a31a40de7e`), made with `python -m text2sql.agent pilot --checks`.
- Every model request goes through `text2sql.agent.ask` with the fixed `REQUEST` settings. A change to the prompt, the tool or a setting changes the prompt fingerprint, and then the pilot must be run again under a new name. The verifier of spec 06 has its own request `VERIFIER_REQUEST` and fingerprint `VERIFIER_ID`. Its modes live in `VERIFIER_MODES`, never in `MODES`, because `MODES` is part of the first fingerprint. The checks of spec 11 live in `text2sql.checks`: they are plain Python, send no request and never read the gold SQL. Their modes live in `CHECKED_MODES` and their fingerprint is `CHECKS_ID` (`07a31a40de7e`). A change to a check, a note or a limit changes it, and then the pilot must run again under a new name.
- `python -m text2sql.agent pilot` and `test` call the paid API. The test run is done: `data/runs/test/runs.jsonl` holds the 1,200 runs of 2026-12-04 (5.20 USD). Never run it again and never change the prompt now, the log is the experiment. The same holds for `--verifier`: `data/runs/test_verified/runs.jsonl` holds the 800 verifier runs of 2026-12-05 (7.47 USD), and the verifier prompt is frozen at fingerprint `09f096fa063b`. `--checks` runs the two modes of spec 11. Its pilot is done. `python -m text2sql.agent test --checks` has never been run and must not be run: the owner decided against a test run of spec 11.
- `data/results/`: `test_scores.csv` and `pilot_scores.csv`, one row per run, rebuilt with `python -m text2sql.evaluation test` or `pilot` (no API). `test_verified_scores.csv` and `pilot_verified_scores.csv` are the scores of the verifier modes, rebuilt with `--name test_verified` or `--name pilot_verified`. `seeded_verdicts.csv` and `seeded_verdicts_v2.csv` hold the seeded check of the verifier and are not agent runs. `pilot_verified_opus_scores.csv` and `seeded_verdicts_opus.csv` are the same two things for spec 07, and `replay_opus_verdicts.csv` is the table of its replay check. `failure_causes.csv` holds the 40 labelled failures of spec 08. `variants_scores.csv` holds the scores of spec 09, rebuilt with `python -m text2sql.evaluation variants`, and `shop_scores.csv` those of spec 10, rebuilt with `python -m text2sql.shop`. `pilot_checked_scores.csv` holds the scores of spec 11, rebuilt with `python -m text2sql.evaluation pilot --name pilot_checked`. Scoring goes through `text2sql.evaluation` only. The match rule, the eleven planned tests of spec 05, the twelve of spec 06, the three of spec 09 and the twelve of spec 11 are fixed: do not change them after seeing results.
- `python -m text2sql.variants --run` and `python -m text2sql.shop --run` call the paid API. Both runs are done, and both commands skip finished runs, so they send nothing now. A new run of either needs the owner's approval. Every question typed into the chat page is a paid request of about a third of a cent.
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
- Analysis: 40 failures labelled by cause. 20 questions rewritten with spelling variants, run in all three modes (60 extra runs outside the 1,200). Spec 09 adds 60 more runs of the same questions in the original spelling as a control in the same batch, approved by the owner on 2026-12-06. Both steps are done: 29 of the 40 labelled failures come from a gold SQL in doubt or an ambiguous question and none from misread Roman Urdu, and no difference between the two spellings was found.
- Demo: chat app on a synthetic shop database, validated with 10 to 20 Roman Urdu shop questions. Done with 16 questions: all 48 validation runs are right.
- Follow-up beyond the proposal (spec 06, asked for by the owner on 2026-12-05): two more modes, `verified` and `verified_reflexion`. A verifier, the same model in a fresh conversation, reads the question, the schema, the SQL and its rows without the gold SQL, and accepts the answer or sends an objection. 800 extra runs outside the 1,200. The first experiment stays untouched.
- Second follow-up (spec 07, asked for by the owner on 2026-12-05): the same two modes with `claude-opus-5-5` as verifier and `claude-sonnet-5-5` still as generator. The verifier prompt stays frozen. Done as a pilot and a replay check of 234 logged statements (4.34 USD). No test run was made, and one would need the owner's approval.
- Third follow-up (spec 11, asked for by the owner on 2026-12-06): two modes, `checked` and `checked_reflexion`, where a Python program checks each statement against the database and sends facts back. No model judges, and the gold SQL is never given to the agent. Done as a pilot only (0.46 USD). Against the gold SQL the new modes are not better: 35 and 31 of 40 right, against 37 and 37. The checks lead the agent to the stored values, and the gold SQL of two `flight_2` questions ignores a stray space. Decision of the owner on 2026-12-06: the self-correction and the Reflexion memory of spec 04 stay the methods of the project, Spider's official reference answers are kept for every score, the limitation is documented and the negative result is kept. The checked modes are used for no result.
- Negative results stand. Every earlier log and result is kept, and no variant is tuned to force an improvement.
