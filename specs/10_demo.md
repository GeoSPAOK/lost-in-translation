# Spec 10: Chat demo on a shop database

| | |
|---|---|
| Status | done on 2026-12-06: 16 questions accepted by the owner as drafted, 48 validation runs for 0.16 USD, all right. Hosting on Streamlit Community Cloud is prepared, the owner deploys |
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
8. **Page.** One Streamlit page. It shows the rows, the SQL, the mode, the number of statements, the time and the cost. With more than one statement it shows each of them. A sidebar holds the mode, the cost of the session, the questions left in the visit, what the shop holds (rule 18), six example questions, the tables and the lessons in memory.
9. **Honest display.** Under every table the page says that a statement that ran is not proof of a right answer. The SQL is always shown.
10. **Key and cost.** The key comes from `.env` through `make_client` and is never shown. Every question on the page is paid: about a third of a cent for the agent and about half a cent for the reader of spec 14.

## Hosting

Asked for by the owner on 2026-12-06: the page runs on Streamlit Community Cloud, straight from the public GitHub repository. The agent and its prompt are unchanged, and the hosted page writes no run log.

11. **Key.** The hosted page gets `ANTHROPIC_API_KEY` from the secrets of the app. Streamlit makes root-level secrets available as environment variables, so the client is built the same way as on the owner's computer. The key is never in the repository, and `.streamlit/secrets.toml` is git ignored.
12. **Limits.** The repository is public, so the page is public, and every question is paid by the owner. The page answers 10 questions per visit and 50 per day for all visitors together, and a question holds at most 300 characters. `QUESTIONS_PER_VISIT` and `QUESTIONS_PER_DAY` in the secrets change the two numbers.
13. **Cost at the limit.** A shop question cost 0.33 cents in the validation, and the dearest of the 1,200 test runs cost 1.56 cents. Going by these, 50 questions a day cost about 0.17 USD a day in the usual case and about 0.80 USD at most. The reader of spec 14 adds about half a cent a question since 2026-12-07, which is 0.25 USD more for 50 questions.
14. **Password, optional.** With `APP_PASSWORD` in the secrets the page asks for it before it shows the chat. Without it everyone with the link can ask.
15. **Hard stop.** The limits of the page are a brake and not a guarantee. The hard stop is a monthly spend limit in the Claude Console, set on a workspace of its own with a key of its own.
16. **Notice.** The page says that the shop is made up, that questions are sent to the Claude API, and that no personal data should be typed.
17. **Dependencies.** Community Cloud installs `requirements.txt` from the root of the repository and runs `streamlit run app.py` there, with Python 3.12. The database is built on the first visit.

## Hosting record

Prepared on 2026-12-06. Not deployed yet: the owner signs in to Streamlit Community Cloud and pastes the key, which nobody else may read.

## Help for the reader

Asked for by the owner on 2026-12-07. The owner typed `last month kitnay shorts nikay` into the page and got nothing to read, and could not see what the shop holds.

18. **What the shop holds.** The sidebar lists the period of the sales, the products by category, the cities and the payment methods, read from the database. Each example question shows its English wording when the mouse is over it.
19. **English first, and checked.** The page shows every question in English before its answer and checks it against the records of the shop. Both come from the guard of [spec 14](14_demo_guard.md), which also words an empty result, a failed statement and a failed request. The agent gets the question exactly as it was typed, and its prompt and its fingerprint `d23d9e11970b` are unchanged.

Record of 2026-12-07. The reported question was asked once more through `agent.answer` in the mode `correction`: one statement, which ran and returned 0, for 0.61 cents. The statement is a fair reading: it counts products with `short` in the name or the category, sold in the month before the real date. The shop sells no shorts, and its sales end on 2026-06-30, so 0 is the true answer. What the page showed the owner is not logged.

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
- With `APP_PASSWORD` set the page shows no chat before the right password is typed. A visit or a day that has used its questions gets a notice, and no request is sent.
- The page shows the English wording above the answer, the agent gets the question as typed, and the cost counts both requests. The checks of the page are tested in spec 14.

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
- The limits of the hosted page are kept in memory. A restart of the page sets the count of the day back, and a reload of the browser starts a new visit. The spend limit in the Claude Console is the hard stop.

## Out of scope

- Writing to the database and user accounts.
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

To host the page, sign in at share.streamlit.io with GitHub, click **Create app**, pick this repository, the branch `main` and the file `app.py`, and paste `ANTHROPIC_API_KEY = "..."` into the secrets under **Advanced settings**. The README lists the steps.
