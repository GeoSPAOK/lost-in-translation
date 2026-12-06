# Spec 10: Chat demo on a shop database

| | |
|---|---|
| Status | done on 2026-12-06: 16 questions accepted by the owner as drafted, 48 validation runs for 0.16 USD, all right |
| Code | `app.py`, `src/text2sql/shop.py` |
| Tests | `tests/test_shop.py` |
| Analysis | `notebooks/10_demo.ipynb` |

## Goal

The proposal asks for a working chat demo on a synthetic shop database, validated with 10 to 20 Roman Urdu shop questions. A small shop keeps its sales in a database, the owner types a question in Roman Urdu or English, and the agent of spec 04 answers with SQL and rows.

The demo is not part of the experiment. It shows the agent on a database it has never seen, and the validation gives a small accuracy figure outside Spider.

## Input

| Item | Value |
|---|---|
| Agent | unchanged: `text2sql.agent.answer`, prompt fingerprint `d23d9e11970b`, the three modes of spec 04 |
| SQL tool | `text2sql.db.run_query`, read-only, as in spec 03 |
| Database | synthetic, built by code with seed 42. No real person, shop or sale is in it |

## Rules

1. **Database.** Four tables: `products` (14 rows), `customers` (12), `sales` (150, from January to June 2026) and `sale_items` (305). Prices are in rupees. The same seed always gives the same rows.
2. **Clean on purpose.** No stray spaces, one spelling per value, and no tie where a question asks for the one top row. The error analysis showed that such things cost answers on Spider, and here the gold answer must be beyond doubt.
3. **One write.** `build_shop` creates the file with `sqlite3`, because the SQL tool cannot write. Every query of the agent, the scoring and the page goes through `run_query`.
4. **Questions.** 16 shop questions, each with an English wording, a Roman Urdu wording and a gold SQL: 4 easy, 5 medium and 7 hard. A language model drafted them. The owner checks every Roman Urdu wording, corrects it where needed and types `yes` in `reviewed`.
5. **Automatic checks.** A question must be plain ASCII, hold the same quoted values and numbers as its English wording, and its gold SQL must run and return rows.
6. **Dates are written out.** A question says `March 2026` and not `last month`, so its answer does not change with the day it is asked.
7. **Validation run.** The 16 Roman Urdu questions in all three modes: 48 runs, about 0.2 USD, with a limit of 1 USD. It needs the owner's approval, which was given on 2026-12-06. Scoring uses `score_runs` with the match rule of spec 05.
8. **Page.** One Streamlit page. It shows the rows, the SQL, the mode, the number of statements, the time and the cost. With more than one statement it shows each of them. A sidebar holds the mode, the cost of the session, six example questions, the tables and the lessons in memory.
9. **Honest display.** Under every table the page says that a statement that ran is not proof of a right answer. The SQL is always shown.
10. **Key and cost.** The key comes from `.env` through `make_client` and is never shown. Every question on the page is a paid request of about a third of a cent.

## Output

| Name | Content |
|---|---|
| `build_shop(path)` | creates the database |
| `shop_questions()` | the questions as read, with the problems of each row |
| `python -m text2sql.shop` | builds the database if it is missing, reports the review, writes `shop_en.csv` and `shop_ur.csv` when the review is complete, and scores the validation log when there is one |
| `python -m text2sql.shop --run` | the paid validation run |
| `app.py` | the page, started with `streamlit run app.py` |
| `data/demo/shop_questions.csv` | the questions. The owner fills `reviewed` and `note` and may correct `question_ur` |
| `data/demo/database/shop/shop.sqlite` | the database, ignored by git and rebuilt by the code |
| `data/runs/shop/runs.jsonl`, `data/results/shop_scores.csv` | the validation runs and their scores |

## Acceptance checks

Automated tests without the API.

- Two builds give the same rows. Every sale has an item, one product is never sold, and a write through the SQL tool is blocked.
- The real questions number 10 to 20, pass the automatic checks, and no question for a top row has a tie.
- The question files are written only when every row is marked `yes`. Without `--run` nothing is sent.
- With a scripted model that sends the gold SQL, the validation makes one run per question and mode in Roman Urdu and scores every run as right.
- The page starts, answers a question from a scripted model with a table, the SQL and the cost, and shows an error instead of crashing when the request fails.

Checked by hand on 2026-12-06: `streamlit run app.py` starts and serves the page. No real question was typed into the page, because that is a paid request outside the approved runs. The validation below ran from the command line through `text2sql.agent.answer`, the function the page calls.

## Validation record

Review: the owner stated on 2026-12-06 that the review was complete and accepted all 16 questions as drafted. The sheet on disk held no mark at that point, so `yes` was typed into `reviewed` for every row on the owner's instruction. No question was changed.

Run on 2026-12-06 with `python -m text2sql.shop --run --budget 1`: 48 runs, 0.16 USD, fingerprint `d23d9e11970b`. The time stamps of the log are in UTC and read 2026-12-05 23:58.

| Mode | Right | 95 percent interval |
|---|---|---|
| `single` | 16 of 16 | 81 to 100 percent |
| `correction` | 16 of 16 | 81 to 100 percent |
| `reflexion` | 16 of 16 | 81 to 100 percent |

- All 48 runs are right: 12 of 12 easy, 15 of 15 medium and 21 of 21 hard.
- 18 of the 48 final statements have the text of the gold SQL. The other 30 are worded differently and return the same rows.
- No statement failed or returned no rows. So no run retried, no lesson was written, and the three modes sent the same single request.
- A run took 1.7 seconds and 0.33 cents.

`data/results/shop_scores.csv` holds the scores. The notebook passes 12 of 12 checks.

## Decisions beyond the proposal

- 16 questions, inside the 10 to 20 of the proposal.
- The validation runs all three modes, not only the mode of the page, so the demo database also gives a small view of the modes on clean data.
- The page shows rows and SQL and writes no sentence as an answer. A sentence would need one more request with a new prompt, outside the frozen agent.

## Known limits

- 16 questions on one clean database say little about real shops, whose data is not clean.
- The questions and their gold SQL were drafted by a language model that also knows how such agents write SQL. They may be easier than what a shop owner really asks.
- A question about `last month` gets a guess, because the agent is not told the date.
- The memory of the page lasts for one browser session.

## Out of scope

- Writing to the database, user accounts and hosting the page.
- Urdu script.

## How to run

```powershell
conda activate ai-agents
pytest tests/test_shop.py
python -m text2sql.shop
python -m text2sql.shop --run
streamlit run app.py
```

The third command calls no API. It builds the database when it is missing and rebuilds the scores from the log. The fourth command made the 48 validation runs. It skips every run that is already in the log, so running it again sends nothing. The last one opens the page in the browser. Every question typed there is a paid request.
