# Lost in Translation

Does self-correction close the low-resource language gap in Text-to-SQL LLM agents?

A study of English against Roman Urdu on the Spider benchmark, with an agent that writes SQL, runs it and repairs its own errors. The model is Claude Sonnet 5.5 (`claude-sonnet-5-5`, effort `high`). The full plan is in `Lost in Translation - MLTA 2026 Project Proposal.pdf`.

## Research objectives

The project retains both of its research objectives. Neither replaces the other.

1. **Language-gap reduction through self-correction.** Does self-correction, with and without Reflexion memory, reduce the Text-to-SQL accuracy gap between English and Roman Urdu? This is the question of the proposal. It is answered with Spider's execution accuracy.
2. **Evaluation reliability.** How reliable is the evaluation itself? A semantic evaluation stands beside the Spider score and shows where the two agree and where they part.

Semantic evaluation means checking whether an answer correctly satisfies the question's intended meaning, rather than simply matching a predefined reference answer.

## Final results

200 Spider questions, each asked in English and in Roman Urdu: 2,000 test runs in five modes. All runs and analyses were finished on 2026-12-06.

### Objective 1: the language gap, by execution accuracy

Execution accuracy is the main metric: an answer is right when its result equals the result of Spider's gold SQL.

| Mode | English | Roman Urdu | Gap |
|---|---|---|---|
| single attempt | 86.5 % | 86.0 % | 0.5 points |
| self-correction | 85.0 % | 82.5 % | 2.5 points |
| self-correction with Reflexion memory | 83.5 % | 82.0 % | 1.5 points |
| self-correction with a verifier (follow-up) | 86.5 % | 83.0 % | 3.5 points |
| verifier and memory (follow-up) | 83.5 % | 83.0 % | 0.5 points |

- **No gap is statistically significant, and self-correction, memory and the verifier did not raise accuracy.** None of the 23 planned tests is below 0.05 after the Holm correction.
- **Error analysis.** Of 40 failed runs labelled by cause, 29 come from a gold SQL in doubt or an ambiguous question, 7 are clear mistakes and 4 are right answers replaced by a retry. None is a misread Roman Urdu wording.
- **Verifier.** It accepted 784 of 794 statements, fixed one question, broke none and doubled the cost of a run. A stronger verifier, Claude Opus 5.5, still accepted 92 % of 117 wrong statements in a replay check, so no test run was made with it.
- **Spelling.** 20 questions in a second common Roman Urdu spelling gave 17, 18 and 17 of 20 right, against 17, 17 and 17 in the original spelling. No difference was found (p = 1.00).
- **Checked feedback, pilot only.** Feedback from Python checks against the database gave 35 and 31 of 40 right, against 37 and 37 for self-correction without and with memory. It is kept as a negative result, and no test run was made.

### Objective 2: evaluation reliability, by semantic accuracy

Two judges of another model (`claude-fable-5-2`) decided for every different result whether it is a true answer to the question. The result of the gold SQL was judged too, and the judges did not know where a result came from.

| Group | Runs | Execution accuracy | Semantic accuracy |
|---|---|---|---|
| single attempt | 400 | 86.2 % | 93.8 % |
| self-correction | 400 | 83.8 % | 96.5 % |
| self-correction with memory | 400 | 82.8 % | 97.0 % |
| self-correction with a verifier | 400 | 84.8 % | 95.8 % |
| verifier and memory | 400 | 83.2 % | 97.5 % |
| English | 1,000 | 85.0 % | 96.4 % |
| Roman Urdu | 1,000 | 83.3 % | 95.8 % |
| All runs | 2,000 | 84.2 % | 96.1 % |

- **The two metrics part.** 292 runs do not match the gold SQL and are judged correct. 53 runs match it and are not judged correct.
- **The gold SQL is not always a true answer.** The judges call the gold result a true answer on 184 of the 200 questions. Eight of the other 16 are on `flight_2`, which stores airport codes and cities with a space around them.
- **The judges agree** on 250 of the 251 results (Cohen's kappa 0.97).
- **The language gap stays small.** It is 0.0 to 1.0 points by semantic accuracy. No gap and no difference between modes is significant under either metric.
- **What is validated.** All verdicts are automated. The owner validated a random sample of 40 by accepting every row as drafted. The other 211 verdicts are not validated. The rubric was written after the pilot and the error analysis were known, so the semantic numbers are a second reading beside execution accuracy and no replacement for it.

### Demo

A chat page on a synthetic shop database answers questions in Roman Urdu or English and shows its SQL. It shows each question in English first, lists in its sidebar what the shop holds, and checks a question against the records before it answers: a product the shop does not carry, a city or payment method it does not have, a misspelled name or a month without sales gets a clear message instead of an empty table. All 48 validation runs, 16 Roman Urdu questions in three modes, are right. The shop data is clean on purpose, so this shows that the demo works and not how the agent does on real shop data.

### Limits

- `claude-sonnet-5-5` rejects `temperature`, so the temperature 0 of the proposal could not be sent. Every run uses effort `high` and one fixed prompt, which keeps conditions equal but does not make outputs deterministic.
- The proposal named Mistral. It is replaced by the Claude API.
- The results hold for one model and one benchmark.
- Negative results are kept as they are. No variant was tuned to force an improvement.

## Steps

Each step has a spec, written before the code, and steps 01 to 12 have a notebook in `notebooks/` with the details and the limits.

| Spec | Step | State |
|---|---|---|
| [01](specs/01_data_selection.md) | Data selection: 200 test and 20 pilot questions | done |
| [02](specs/02_translation.md) | Roman Urdu translation: 220 drafts, then human review | done |
| [03](specs/03_sql_tool.md) | Read-only SQL tool with guards and limits | done |
| [04](specs/04_agent.md) | Agent with three modes | done: 1,200 test runs, 5.20 USD |
| [05](specs/05_evaluation.md) | Evaluation: execution accuracy, language gap, McNemar tests | done |
| [06](specs/06_verifier.md) | Follow-up: an LLM verifier as a second reason to retry | done: 800 test runs, 7.47 USD |
| [07](specs/07_verifier_model.md) | Follow-up: Claude Opus 5.5 as the verifier | done as a pilot and a replay check, 4.34 USD, no test run |
| [08](specs/08_error_analysis.md) | Error analysis: 40 failed runs labelled by cause | done |
| [09](specs/09_spelling_variants.md) | Spelling variants of 20 Roman Urdu questions | done: 120 runs, 0.49 USD |
| [10](specs/10_demo.md) | Chat demo on a synthetic shop database | done: 48 validation runs, 0.16 USD |
| [11](specs/11_checked_feedback.md) | Follow-up: self-correction with checks in Python | pilot only, 0.46 USD, closed as a negative result |
| [12](specs/12_semantic_evaluation.md) | Follow-up: semantic accuracy beside the Spider score | done: a sample of 40 verdicts validated by the owner, 2.94 USD |
| [13](specs/13_reproducibility.md) | Reproducibility: one command rebuilds and checks every derived file | done: a fresh clone passes the check and the tests, a new environment is not tried yet |
| [14](specs/14_demo_guard.md) | Checked answers in the chat demo: a question is read and checked against the records of the shop first | done, demo only, no experiment changed |

## Reproduce

```powershell
git clone https://github.com/SafiUllahAdam/lost-in-translation.git
cd lost-in-translation
conda env create -f environment.yml
conda activate ai-agents
python -m text2sql.reproduce
pytest
```

`python -m text2sql.reproduce` downloads Spider (about 200 MB) on its first run, rebuilds every benchmark, score and result file from the stored logs and review sheets, and checks that each one comes back byte for byte. It needs no API key, costs nothing and leaves the folder unchanged. [REPRODUCE.md](REPRODUCE.md) explains each step and how to move the project to another computer. [AGENT_GUIDE.md](AGENT_GUIDE.md) gives a coding agent the same steps with the expected output of each.

## Commands

| Command | Does | Paid API |
|---|---|---|
| `python -m text2sql.reproduce` | rebuilds every derived file and checks it byte for byte | no |
| `pytest` | runs the test suite | no |
| `python -m text2sql.evaluation test` | scores the test runs against the gold SQL. `--name test_verified` scores the verifier runs | no |
| `python -m text2sql.analysis` | rebuilds the table of failure causes | no |
| `python -m text2sql.semantic test` | rebuilds both metrics per run from the stored judgements | no |
| `python -m text2sql.shop` | builds the shop database of the demo | no |
| `streamlit run app.py` | opens the chat demo | yes, about 0.8 cents per question |
| `python -m text2sql.agent pilot` or `test` | runs the agent. `--verifier` runs the verifier modes | yes |

The paid runs are done and stored in `data/runs/`: the logs are the experiment. The agent command skips every run that is already in a log, stops at 5 USD unless `--budget` gives another limit, and refuses a log made with another prompt.

Paid commands and the chat page read `ANTHROPIC_API_KEY` from a `.env` file in this folder: copy `.env.example` to `.env` and put the key in. The file is ignored by git.

## Chat demo

```powershell
python -m text2sql.shop
streamlit run app.py
```

The page can also run on [Streamlit Community Cloud](https://share.streamlit.io), straight from this repository:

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

Every question on the hosted page is paid with that key, and the page is public. It answers 10 questions per visit and 50 per day for all visitors together. Set a monthly spend limit in the Claude Console as the hard stop. The key is never in the repository.

## Layout

| Path | Content |
|---|---|
| `specs/` | one spec per step |
| `src/text2sql/` | all logic, imported by tests and notebooks |
| `tests/` | pytest suite |
| `notebooks/` | one analysis notebook per step |
| `app.py` | the chat demo, a Streamlit page |
| `data/benchmark/` | the questions in each language |
| `data/translation/` | Roman Urdu drafts and the human review sheets |
| `data/runs/` | run logs of the agent, one folder per run |
| `data/results/` | scores, one row per run |
| `data/analysis/` | labelled failures, the semantic judgements and their review sheets |
| `data/demo/` | the shop questions of the demo |
| `data/raw/` | the Spider download, ignored by git |
| `reports/figures/` | figures saved by the notebooks |
| `REPRODUCE.md` | the guide to rebuild every result on a new computer |
| `AGENT_GUIDE.md` | the same steps for a coding agent, with the expected output of each and the chat demo |
| `environment.yml`, `requirements.txt`, `requirements.lock.txt` | the pinned environment |
| `.env.example` | where the API key goes, without a key |

## Data and license

The benchmark is built from the Spider dev set (Yu et al., EMNLP 2018), which is distributed under CC BY-SA 4.0. The files in `data/benchmark/` are derived from it, so the same license applies to them.

The Roman Urdu questions were drafted by a language model and reviewed by the owner, a native speaker. A second native speaker checked a sample of 52. The steps are in [spec 02](specs/02_translation.md).
