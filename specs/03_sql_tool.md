# Spec 03: Read-only SQL tool

| | |
|---|---|
| Status | implemented |
| Code | `src/text2sql/db.py` |
| Tests | `tests/test_db.py` |
| Analysis | `notebooks/03_sql_tool.ipynb` |

## Goal

Give the agent one safe way to touch a database. The tool runs a single SQL statement written by the model, can never change a database, always comes back within a fixed time, and reports what happened in a form the agent can act on. The evaluation and the demo use the same tool, so every query in the project runs under the same rules.

## Input

| Item | Value |
|---|---|
| Databases | the 20 Spider dev databases in `data/raw/spider/database/` |
| Measured on | all 1,034 gold queries of the dev set |
| Slowest gold query | about 1 second (0.9 to 1.3 seconds over repeated runs) |
| Largest gold result | 20,662 rows |

## Rules

1. **Read-only file.** The database file is opened in SQLite read-only mode, so the operating system level connection cannot write.
2. **Allow-list of operations.** SQLite asks an authorizer before every operation of a statement. Only four are allowed: select, read a column, call a function, use a recursive `WITH`. Insert, update, delete, create, drop, alter, attach, pragma, transactions and everything else are denied. The check looks at what the statement does, not at the words in its text, so it cannot be fooled by comments or spelling.
3. **One statement.** A text with more than one statement is refused before anything runs. A text with no statement is an error.
4. **Time limit.** A query is interrupted after 10 seconds. This is about eight times the slowest gold query measured.
5. **Row cap.** At most 100,000 rows are fetched. A larger result is cut and flagged as truncated. The largest gold result has 20,662 rows, so a truncated result can never equal a gold result and the cap cannot change a correctness verdict.
6. **Value size cap.** A single text or blob value may hold at most 1,000,000 bytes.
7. **Status.** Every call returns one of five statuses.

   | Status | Meaning |
   |---|---|
   | `ok` | the statement ran and returned at least one row |
   | `empty` | the statement ran and returned no rows |
   | `error` | SQLite rejected the statement, with its message |
   | `blocked` | rule 2 denied an operation |
   | `timeout` | rule 4 stopped the query |

8. **No verdict on correctness.** `ok` means the SQL ran. It never means the answer is right. Only the evaluation of spec 05 decides that.
9. **Result text.** A result is shown as plain text: the number of rows, the column names and the first 5 rows. Long values are cut at 80 characters and a missing value is shown as `NULL`. The same text goes to the model in both languages.
10. **Schema text.** The schema of a database is the list of its `CREATE TABLE` statements as stored in the database, in creation order. No sample rows are added in this spec.
11. **No leakage.** The tool never sees gold SQL or gold results. Limits were set from gold queries of the whole dev set, which reveals nothing about any single answer.

## Output

Three functions in `src/text2sql/db.py`.

| Function | Returns |
|---|---|
| `run_query(db_path, sql)` | a dict with `status`, `columns`, `rows`, `truncated`, `error` and `seconds`. Since spec 11 also `reads`: the tables and columns SQLite read for the statement |
| `result_text(result)` | the plain text view of a result (rule 9) |
| `schema_text(db_path)` | the schema as text (rule 10) |

The limits live in `src/text2sql/config.py`: `QUERY_TIMEOUT_S`, `MAX_ROWS`, `MAX_VALUE_BYTES`, `SHOWN_ROWS` and `SHOWN_CELL_CHARS`.

The gold check of spec 01 now runs through this tool with the time limit and row cap switched off. Its output files are unchanged.

## Acceptance checks

Each one is an automated test.

- A read returns its columns and rows. A query without rows returns `empty`.
- Insert, update, delete, drop, create, alter, attach, pragma, vacuum and begin are all `blocked`, and the database file is byte for byte unchanged afterwards.
- Two statements in one text are refused and neither runs.
- An endless query comes back as `timeout` close to the limit.
- A result above the row cap is cut to the cap and flagged.
- An oversized value is an error.
- A missing database file is an error, not a crash.
- Every gold query of the 220 benchmark questions runs under the default limits and returns the row count recorded in spec 01.
- The schema text holds every table and no internal SQLite table.

## Decisions beyond the proposal

The proposal says the agent "runs the SQL on SQLite". These choices fill that gap and belong in the report.

- Rules 2 to 6, the guards and their limits.
- Rule 7, the five statuses. The agent retries on everything except `ok`, following the empty result rule in `CLAUDE.md`.
- Rule 9, how much of a result the model sees.
- Rule 10, schema as `CREATE TABLE` text without sample rows.

## Known limits

- Timing depends on the machine. Latency figures in later specs compare modes on one machine only.
- Pragmas are blocked, so the model cannot inspect the schema by itself. The schema text is its only view.
- The memory used by one query is bounded by rules 5 and 6 together, not by a hard memory limit.

## Out of scope

- The tool definition sent to the Claude API, prompts and the retry loop (spec 04).
- Comparing a result with the gold result (spec 05).
- Sample rows in the schema text. Spec 04 may add them after a check on the pilot set.

## How to run

```powershell
conda activate ai-agents
pytest tests/test_db.py
```
