# Spec 09: Spelling variants

| | |
|---|---|
| Status | done on 2026-12-06: 20 variants accepted by the owner as drafted, 120 runs for 0.49 USD |
| Code | `src/text2sql/variants.py`, `src/text2sql/agent.py` |
| Tests | `tests/test_variants.py`, `tests/test_agent.py` |
| Analysis | `notebooks/09_spelling_variants.ipynb` |

## Goal

Roman Urdu has no standard spelling: `kya` or `kia`, `zyada` or `ziada`. The benchmark holds one spelling per question. The proposal asks for a robustness check: 20 questions rewritten with common spelling variants. This step measures whether the agent answers a question as well when the same words are spelled another way.

## Input

| Item | Value |
|---|---|
| Questions | 20 of the 200 test questions, 5 per difficulty level, drawn at random with seed 42 |
| Original spelling | their reviewed Roman Urdu text in `data/benchmark/test_ur.csv`, unchanged |
| Agent | unchanged: prompt fingerprint `d23d9e11970b`, the three modes of spec 04 |

## Rules

1. **Only the spelling changes.** A variant has the same words in the same order as the original. English words, names, numbers and quoted text stay exactly as they are.
2. **Draft, then review.** A language model drafts the 20 variants, as in spec 02. The owner, a native speaker, checks every one: is this a spelling people really type, and is the meaning the same? The owner corrects `variant_ur` where needed and types `yes` in `reviewed`.
3. **Automatic checks.** A variant must pass the checks of spec 02 (plain ASCII, the same quoted values and numbers as the English), have the same number of words as the original, and differ from it in at least 2 words.
4. **Frozen files.** `draft_variants.csv` is never edited. `review_variants.csv` holds the owner's work and is written once and never overwritten. `test_ur.csv` is not touched.
5. **Runs.** One split named `variants` with two spellings as its two languages: `ur` is the original spelling, `urv` the variant. Both run in all three modes, side by side and question by question, in the fixed order. Each spelling has a memory of its own.
6. **Why the original runs again.** The runs in the original spelling are the control. They are made in the same batch and start with the same empty memory as the variant runs. Comparing the variant with the old test log alone would mix the spelling with the chance between two identical requests and, in `reflexion`, with a different memory.
7. **Cost and approval.** 120 runs, about 0.6 USD, with a limit of 2 USD. The runs need the owner's approval. The plan so far named 60 extra runs, the 60 control runs are new. The owner approved the 120 runs on 2026-12-06.
8. **Scoring** goes through `text2sql.evaluation` with the match rule of spec 05.

## Planned comparisons

Fixed now, before any variant run exists.

| Question | Comparison | Count |
|---|---|---|
| Does another spelling change accuracy? | variant minus original spelling in each mode, McNemar's exact test on the 20 questions, Holm correction over the three | 3 |
| How large is plain chance? | original spelling in this batch against the same 20 questions in the test log, in `single` and `correction` | reported, no test |
| Does the SQL change at all? | share of questions whose first statement is the same text in both spellings | reported, no test |

Also reported per spelling and mode: valid SQL rate, attempts, tokens and time.

With 20 questions only a large effect can be shown. A test reaches p < 0.05 only if at least 6 questions change in one direction and none in the other. A smaller difference is reported as it is, without a claim.

## Output

| Name | Content |
|---|---|
| `variant_problems(english, original, variant)` | the automatic checks one variant fails |
| `variant_table()` | one row per sampled question with the original, the draft and the owner's variant |
| `run_benchmark(..., languages)` | a split may now name its own languages. The default is unchanged |
| `data/translation/draft_variants.csv` | the frozen drafts |
| `data/translation/review_variants.csv` | the review sheet. The owner fills `variant_ur`, `reviewed` and `note` |
| `data/benchmark/variants_en.csv`, `variants_ur.csv`, `variants_urv.csv` | the split, written when the review is complete |
| `data/runs/variants/runs.jsonl` | the 120 runs |
| `data/results/variants_scores.csv` | their scores |

`python -m text2sql.variants` does the next possible step and says what is left. It sends nothing to the API unless `--run` is given.

## Acceptance checks

Automated tests without the API.

- A variant with another number of words, with fewer than 2 changed words or with a changed number is reported.
- The review sheet is created once from the drafts and never overwritten.
- The three benchmark files are written only when every row is marked `yes` and passes the checks. They hold the same questions in the same order, and only the question text differs.
- Without `--run` no request is sent.
- A split can run in languages of its own. Each language keeps its own memory, and the prompt fingerprint stays `d23d9e11970b`.
- The 20 real drafts pass the automatic checks, and the original text equals `test_ur.csv`.

## Drafts record

Written on 2026-12-06. The 20 questions: T002, T006, T011, T020, T026, T027, T034, T040, T045, T060, T062, T069, T123, T136, T146, T169, T176, T183, T189 and T192. Each draft changes between 2 and 12 words. The spellings used most: `ziada` for `zyada`, `kia` for `kya`, `hy` for `hai`, `hen` for `hain`, `or` for `aur`, `main` for `mein`, `kay` for `ke`, `nam` for `naam`, `nahin` for `nahi`.

In the test log the agent answered 18, 18 and 17 of these 20 questions right in Roman Urdu, in `single`, `correction` and `reflexion`.

Review: the owner stated on 2026-12-06 that the review was complete and accepted all 20 variants as drafted. The sheet on disk held no mark at that point, so `yes` was typed into `reviewed` for every row on the owner's instruction. No variant was changed. 129 of the 266 words are respelled.

## Run record

Run on 2026-12-06 with `python -m text2sql.variants --run --budget 2`: 120 runs, 0.49 USD, fingerprint `d23d9e11970b`. The time stamps of the log are in UTC and read 2026-12-05 23:57.

| Mode | Original spelling | Variant spelling | Only variant right | Only original right | p | p after Holm |
|---|---|---|---|---|---|---|
| `single` | 17 of 20 | 17 of 20 | 0 | 0 | 1.00 | 1.00 |
| `correction` | 17 of 20 | 18 of 20 | 1 | 0 | 1.00 | 1.00 |
| `reflexion` | 17 of 20 | 17 of 20 | 0 | 0 | 1.00 | 1.00 |

- No difference between the spellings was found. One question ends differently: T011 in `correction`, right in the variant. Its statement lists each city name once with `DISTINCT`, which is about duplicates and not about the spelling.
- The same three questions fail in both spellings: T006, T011 and T062. The other 17 are right in all six conditions.
- Plain chance: the original spelling got 18 of 20 right in `single` and `correction` in the test run and 17 in this batch. T006 ended differently with the identical text.
- First statement with the same text in both spellings: 14, 12 and 14 of 20. Between two repeats of one spelling: 15 to 17 of 20. This second figure was added after the runs and is a description only.
- No statement failed or returned no rows. So no run retried, no lesson was written, and the three modes sent the same single request. The batch says nothing about self-correction under another spelling.
- Every statement was valid SQL. A run took about 2.2 seconds and 0.4 cents.
- No question was lost to the variant spelling. With 20 questions a true loss on up to about 14 percent of questions cannot be ruled out.

`data/results/variants_scores.csv` holds the scores. The notebook passes 12 of 12 checks.

## Decisions beyond the proposal

- The proposal names 20 rewritten questions and no design. The control runs in the original spelling are added here (rules 5 and 6).
- The variants are drafted by a language model and decided by the owner, as in spec 02.
- The sample is drawn from all 200 questions, not only from those the agent answered right. So the check can show a loss and a gain.

## Known limits

- 20 questions give little power (see Planned comparisons).
- One variant per question. Real users spell in many more ways, and they also change words and mix in Urdu script.
- The variants were chosen by a model and one native speaker. Other speakers may spell differently.
- The memory of `reflexion` sees only 20 questions here, against 200 in the first experiment. The control has the same memory, so the comparison is fair, but the accuracy in this mode is not comparable with the test run.

## Out of scope

- Variants of the English questions.
- Changes of words, grammar or script.

## How to run

```powershell
conda activate ai-agents
pytest tests/test_variants.py
python -m text2sql.variants
python -m text2sql.variants --run
python -m text2sql.evaluation variants
```

The third command calls no API. It reports the review and writes the three benchmark files. The fourth command made the 120 runs. It skips every run that is already in the log, so running it again sends nothing. The last one calls no API and rebuilds the scores.
