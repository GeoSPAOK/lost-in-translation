# Lost in Translation

Does self-correction close the low-resource language gap in Text-to-SQL LLM agents?

A study of English against Roman Urdu on the Spider benchmark, with an agent that writes SQL, runs it and repairs its own errors. The full plan is in `Lost in Translation - MLTA 2026 Project Proposal.pdf`.

## Research objectives

The project retains both of its research objectives. Neither replaces the other.

1. **Language-gap reduction through self-correction.** Does self-correction, with and without Reflexion memory, reduce the Text-to-SQL accuracy gap between English and Roman Urdu? This is the question of the proposal. It is answered with Spider's execution accuracy in specs 01 to 11.
2. **Evaluation reliability.** How reliable is the evaluation itself? Spec 12 puts a semantic evaluation beside the Spider score and reports where the two agree and where they part.

Semantic evaluation means checking whether an answer correctly satisfies the question's intended meaning, rather than simply matching a predefined reference answer.

## Progress

| Spec | Step | State |
|---|---|---|
| [01](specs/01_data_selection.md) | Data selection: 200 test and 20 pilot questions | done |
| [02](specs/02_translation.md) | Roman Urdu translation: 220 drafts, then human review | done |
| [03](specs/03_sql_tool.md) | Read-only SQL tool with guards and limits | done |
| [04](specs/04_agent.md) | Agent with three modes, pilot and the 1,200 test runs | done |
| [05](specs/05_evaluation.md) | Evaluation: execution accuracy, language gap, McNemar tests | done |
| [06](specs/06_verifier.md) | Follow-up: an LLM verifier as a second reason to retry, 800 more test runs | done |
| [07](specs/07_verifier_model.md) | Follow-up: a stronger model, Claude Opus 5.5, as the verifier | done, pilot and replay check, no test run |
| [08](specs/08_error_analysis.md) | Error analysis: 40 failed runs labelled by cause | done |
| [09](specs/09_spelling_variants.md) | Spelling variants of 20 Roman Urdu questions, 120 more runs | done |
| [10](specs/10_demo.md) | Chat demo on a synthetic shop database, 48 validation runs | done |
| [11](specs/11_checked_feedback.md) | Follow-up: self-correction with checks in Python against the database | pilot done, closed as a negative result, no test run |
| [12](specs/12_semantic_evaluation.md) | Follow-up: a second metric, semantic accuracy, judged beside the Spider score | done for the pilot and the test set, a sample of 40 verdicts validated by the owner, 2.94 USD |
| [13](specs/13_reproducibility.md) | Reproducibility: one command rebuilds every derived file and compares it with the stored one | done: a fresh clone passes the check and the tests, a new environment is not tried yet |

## Layout

| Path | Content |
|---|---|
| `specs/` | one spec per step, written before the code |
| `src/text2sql/` | all logic, imported by tests and notebooks |
| `tests/` | pytest suite |
| `notebooks/` | one analysis notebook per spec |
| `data/benchmark/` | frozen benchmark files, committed |
| `data/translation/` | Roman Urdu drafts and the human review sheets, committed |
| `data/analysis/` | the 40 sampled failures with suggested causes and the owner's labels, and the semantic judgements of spec 12, committed |
| `data/demo/` | the shop questions of the demo, committed. Its database is rebuilt by the code |
| `app.py` | the chat demo, a Streamlit page |
| `data/runs/` | run logs of the agent, one folder per run, committed |
| `data/results/` | scores of the runs, one row per run, committed |
| `data/raw/` | downloaded datasets, ignored by git |
| `reports/figures/` | figures saved by the notebooks |
| `REPRODUCE.md` | the guide to rebuild every result on a new computer |
| `environment.yml`, `requirements.txt`, `requirements.lock.txt` | the pinned environment |
| `.env.example` | where the API key goes, without a key |

## Setup and reproduction

```powershell
git clone https://github.com/SafiUllahAdam/lost-in-translation.git
cd lost-in-translation
conda env create -f environment.yml
conda activate ai-agents
python -m text2sql.reproduce
pytest
```

`python -m text2sql.reproduce` downloads Spider (about 200 MB) on its first run, rebuilds every benchmark, score and result file from the stored logs and review sheets, and checks that each one comes back byte for byte. It needs no API key, costs nothing and leaves the folder unchanged. [REPRODUCE.md](REPRODUCE.md) explains each step, what is rebuilt from what, and how to move the project to another computer.

Steps that call the Claude API read `ANTHROPIC_API_KEY` from a `.env` file in this folder: copy `.env.example` to `.env` and put the key in. The file is ignored by git. Only the paid commands and the chat page need the key. The check, the tests and the notebooks run without it.

To read the analysis, open a notebook in `notebooks/` in VS Code and pick the kernel **Python (ai-agents)**. `python -m ipykernel install --user --name ai-agents --display-name "Python (ai-agents)"` registers it once.

## Run the agent

```powershell
python -m text2sql.agent pilot
```

This calls the paid Claude API. It runs the 20 pilot questions in both languages and all three modes, and appends every run to `data/runs/pilot/runs.jsonl`. Three safety rules are built in:

- It stops at 5 USD unless `--budget` gives another limit.
- It skips every run that is already in the log, so a stopped run continues where it ended.
- It refuses a log that was made with another prompt. Use `--name` for a new folder.

`python -m text2sql.agent test` made the 1,200 runs of the experiment on 2026-12-04, for 5.20 USD. They are saved in `data/runs/test/runs.jsonl`. The command skips finished runs, so running it again sends nothing.

With `--verifier` the same two commands run the two verifier modes of spec 06 and write to `data/runs/pilot_verified/` and `data/runs/test_verified/`. That test run is done too: 800 runs on 2026-12-05, for 7.47 USD.

## Score the runs

```powershell
python -m text2sql.evaluation test
```

This compares the final SQL of every test run with the gold SQL and writes `data/results/test_scores.csv`. It calls no API. The result:

| Mode | English | Roman Urdu | Gap |
|---|---|---|---|
| single attempt | 86.5 % | 86.0 % | 0.5 points |
| self-correction | 85.0 % | 82.5 % | 2.5 points |
| self-correction with memory | 83.5 % | 82.0 % | 1.5 points |

No gap is statistically significant, and retry and memory did not raise accuracy. The reasons and the limits are in [notebook 05](notebooks/05_evaluation.ipynb).

## Verifier follow-up

In the first experiment the agent retried only after an SQL error or an empty result. A statement that ran and returned the wrong rows was never questioned. [Spec 06](specs/06_verifier.md) adds two modes with a verifier: a second request to the same model reads the question, the schema, the SQL and its rows, and accepts the answer or sends an objection back. It never sees the gold SQL.

```powershell
python -m text2sql.evaluation test --name test_verified
```

This scores the 800 runs of the two new modes and writes `data/results/test_verified_scores.csv`. It calls no API. The result:

| Mode | English | Roman Urdu | Gap |
|---|---|---|---|
| self-correction with a verifier | 86.5 % | 83.0 % | 3.5 points |
| the same with memory | 83.5 % | 83.0 % | 0.5 points |

The verifier accepted 784 of 794 statements. It fixed one question, broke none and doubled the cost of a run. Accuracy and the language gap did not change in a way that holds after the correction for twelve planned tests. The details and the limits are in [notebook 06](notebooks/06_verifier.ipynb).

[Spec 07](specs/07_verifier_model.md) asks whether a stronger model sees more. Claude Opus 5.5 read 234 first statements from the log of spec 06, with the same frozen prompt. It rejected 9 of the 117 wrong ones, where the first verifier rejected 4, and 2 of the 117 right ones, the same two. It still accepted 92 % of the wrong statements. In the best case that would add 3 right answers of 200 in one condition, too few to show in a test, so no test run was made with this verifier. Both verifiers are compared in [notebook 07](notebooks/07_verifier_model.ipynb).

## Error analysis

[Spec 08](specs/08_error_analysis.md) labels 40 of the 189 failed runs of the first experiment by cause, 20 per language. A language model suggested a cause for each failure from its evidence, and the owner accepted all 40 as drafted.

| Cause | English | Roman Urdu |
|---|---|---|
| gold SQL in doubt | 9 | 9 |
| ambiguous question | 5 | 6 |
| right answer replaced by a retry | 3 | 1 |
| clear mistake: wrong table, column, value or logic | 3 | 4 |
| misunderstood Roman Urdu | 0 | 0 |

In 29 of the 40 failures the gold SQL or the question leaves room: the statement of the agent is a fair answer and the metric counts it as wrong. No failure is a misread Roman Urdu wording. The details and the limits are in [notebook 08](notebooks/08_error_analysis.ipynb).

```powershell
python -m text2sql.analysis
```

This rebuilds `data/results/failure_causes.csv` from the label sheet. It calls no API.

## Spelling variants

Roman Urdu has no standard spelling. [Spec 09](specs/09_spelling_variants.md) rewrites 20 test questions in another common spelling, such as `kia` for `kya` and `ziada` for `zyada`, and runs both spellings in all three modes in one batch: 120 runs on 2026-12-06, for 0.49 USD.

| Mode | Original spelling | Variant spelling |
|---|---|---|
| single attempt | 17 of 20 | 17 of 20 |
| self-correction | 17 of 20 | 18 of 20 |
| self-correction with memory | 17 of 20 | 17 of 20 |

No difference was found: p = 1.00 in all three planned tests. One question ended differently, and plain chance moved one question too. With 20 questions only a large effect could show. The details are in [notebook 09](notebooks/09_spelling_variants.ipynb).

```powershell
python -m text2sql.evaluation variants
```

This rebuilds `data/results/variants_scores.csv` from the log. It calls no API.

## Chat demo

```powershell
python -m text2sql.shop
streamlit run app.py
```

The first command builds the synthetic shop database when it is missing and calls no API. The second opens a chat page: type a question about the shop in Roman Urdu or English, and the agent shows its SQL and the rows. Every question is a paid request of about a third of a cent.

[Spec 10](specs/10_demo.md) validates the demo with 16 Roman Urdu shop questions in all three modes: 48 runs on 2026-12-06, for 0.16 USD. All 48 answers are right. The shop data is clean on purpose and the questions are few, so this shows that the demo works and not how the agent does on real shop data. The details are in [notebook 10](notebooks/10_demo.ipynb).

### Host the demo

The page can run on [Streamlit Community Cloud](https://share.streamlit.io), straight from this repository.

1. Sign in with GitHub, click **Create app**, then **Yup, I have an app**.
2. Fill in the repository `SafiUllahAdam/lost-in-translation`, the branch `main` and the main file path `app.py`.
3. Open **Advanced settings**, keep Python 3.12 and paste the secrets:

   ```toml
   ANTHROPIC_API_KEY = "your key"
   # Optional: ask visitors for a password, or change the limits
   # APP_PASSWORD = "a password"
   # QUESTIONS_PER_VISIT = 10
   # QUESTIONS_PER_DAY = 50
   ```

4. Save and deploy. The first start takes a few minutes.

Every question on the hosted page is paid with that key, and the page is public. It answers 10 questions per visit and 50 per day for all visitors together. Set a monthly spend limit in the Claude Console as the hard stop. The key is never in the repository. The rules are in [spec 10](specs/10_demo.md).

## Checked feedback follow-up

[Spec 11](specs/11_checked_feedback.md) gives self-correction feedback it can rely on. After a statement ran, a Python program checks it against the database: is every quoted text stored in the column it is compared with, is the result more than one row of NULL, and does the statement use the values the question spells out. A finding goes back to the model as a fact, for example that `APG` is stored as ` APG`. No model judges the answer, and the gold SQL is never read.

```powershell
pytest tests/test_checks.py
python -m text2sql.agent pilot --checks --budget 1
python -m text2sql.evaluation pilot --name pilot_checked
python -m text2sql.analysis --gold
```

The second command calls the paid API. The pilot is done (80 runs, 0.46 USD), so it sends nothing now.

| Mode | Right of 40 pilot runs |
|---|---|
| `correction` | 37 |
| `reflexion` | 37 |
| `checked` | 35 |
| `checked_reflexion` | 31 |

The checks did what they were built for: 8 runs got a finding, all 8 findings are true, and the model followed every one. Against the gold SQL this did not help. One question was fixed in 4 runs, as `correction` also fixes it. Another was lost in 4 runs: its gold SQL ignores a space that the database stores in front of every airport code, and the corrected statement no longer matches it. All 8 findings came after an empty result, so the checks never started a retry of their own. Twenty questions cannot carry a test: this is a pilot result and no claim.

No test run was made, and none is planned. On 2026-12-06 the owner decided to keep the self-correction of spec 04 as the method of the project, to keep Spider's official gold SQL for every score, and to keep this negative result with its limitation written down. Part of the drop is an evaluation gap: corrections that the database supports disagree with the official gold SQL. Other errors contributed too.

`data/analysis/gold_review_test.csv` and `gold_review_pilot.csv` list the 44 test questions and the 7 pilot questions that a logged run got wrong, as evidence. Their verdict columns are optional and feed no result. The details are in [notebook 11](notebooks/11_checked_feedback.ipynb).

## Semantic evaluation follow-up

[Spec 12](specs/12_semantic_evaluation.md) serves the second research objective, evaluation reliability, and adds a second metric beside execution accuracy. Semantic evaluation means checking whether an answer correctly satisfies the question's intended meaning, rather than simply matching a predefined reference answer. Execution accuracy asks whether a result equals the result of Spider's gold SQL. Semantic accuracy asks whether a result is a true answer to the question on this database. Two judges decide that for every different result of every run, the result of the gold SQL included, without knowing where a result comes from. They follow one written rubric and give SQL queries as evidence, which the program runs again and stores. Spider's data, the gold SQL, the match rule and every earlier score stay unchanged, and execution accuracy stays the main metric.

Every judge is the model `claude-fable-5-2`, which is not the model that writes the SQL. The judges of the pilot and of 320 of the 400 test judgements are Claude Code agents, which use no API credits. The other 80 test judgements came through the paid Claude API with the same model, the same rubric and the same packets, after the session limit of Claude Code was reached: 2.94 USD at batch price, a check on five pilot questions included.

```powershell
pytest tests/test_semantic.py
python -m text2sql.semantic pilot
python -m text2sql.semantic test
```

None of these commands calls an API. The last two read the stored judgements and rebuild `data/results/semantic_pilot.csv` and `semantic_test.csv`. The test set, 2,000 runs on 200 questions:

| Group | Runs | Execution accuracy | Semantic accuracy |
|---|---|---|---|
| `single` | 400 | 86.2 % | 93.8 % |
| `correction` | 400 | 83.8 % | 96.5 % |
| `reflexion` | 400 | 82.8 % | 97.0 % |
| `verified` | 400 | 84.8 % | 95.8 % |
| `verified_reflexion` | 400 | 83.2 % | 97.5 % |
| English | 1,000 | 85.0 % | 96.4 % |
| Roman Urdu | 1,000 | 83.3 % | 95.8 % |
| All runs | 2,000 | 84.2 % | 96.1 % |

- The two judges gave the same verdict for 250 of the 251 results (Cohen's kappa 0.97): 231 correct, 18 incorrect and 2 uncertain. All 1,319 evidence queries ran again.
- 292 runs do not match the gold SQL and are judged correct. For 185 of them the gold result is judged correct too: the question allows two answers, through a tie, repeated rows, a further column or a second reading.
- 53 runs match the gold SQL and are not judged correct. The judges call the gold result a true answer on 184 of the 200 questions. Eight of the other 16 are `flight_2`, which stores airport codes and cities with a space around them.
- By execution the modes with self-correction lie below `single`, by the semantic verdict above it. Neither difference is significant: of the 23 planned tests of specs 05 and 06 none is below 0.05 after the Holm correction, under either metric.
- The language gap is 0.5 to 3.5 points by execution and 0.0 to 1.0 points by the semantic verdict. No gap is significant under either metric.

All verdicts are automated: two judges of one model made them. `data/analysis/semantic_review_test.csv` holds every verdict with its evidence and marks a random sample of 40. The owner validated that sample on 2026-12-06 by accepting all 40 rows as drafted: 37 correct, 2 incorrect and 1 uncertain. The other 211 verdicts of the test set are not validated. The rubric was written after the pilot runs and the 40 failures of spec 08 were known. So the semantic numbers are a second reading beside execution accuracy and no replacement for it.

The pilot came first, with 20 questions and four more conditions:

| Condition, 40 pilot runs each | Execution accuracy | Semantic accuracy |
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

The two judges gave the same verdict for all 27 results of the pilot. 30 runs match the gold SQL and are not judged correct, on the two `flight_2` questions. 39 runs do not match the gold SQL and are judged correct. Without the two `flight_2` questions every condition lies between 94.4 and 100 %, so the pilot does not show that one mode is better. `data/analysis/semantic_review_pilot.csv` holds its 27 verdicts, which are not validated. The details are in [notebook 12](notebooks/12_semantic_evaluation.ipynb).

## Roman Urdu review

1. Open `data/translation/review_owner.csv` in Excel. Correct `final_ur` where the Roman Urdu is wrong or unnatural, and type `yes` in `reviewed` for every row. Save as CSV.
2. Run `python -m text2sql.translation`. It writes `pilot_ur.csv` and creates `review_second.csv` with 52 sampled questions.
3. The second speaker fills `meaning_ok` and `natural` with `yes` or `no`.
4. Run the command again. It writes `test_ur.csv` and `translation_manifest.json`.

Quoted text, numbers and names must stay exactly as in the English. The command lists every row that breaks this.

## Data and license

The benchmark is built from the Spider dev set (Yu et al., EMNLP 2018), which is distributed under CC BY-SA 4.0. The files in `data/benchmark/` are derived from it, so the same license applies to them.
