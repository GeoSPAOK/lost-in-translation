# Spec 02: Roman Urdu translation

| | |
|---|---|
| Status | implemented |
| Code | `src/text2sql/translation.py` |
| Tests | `tests/test_translation.py` |
| Analysis | `notebooks/02_translation.ipynb` |

## Goal

Build the Roman Urdu half of the benchmark: one natural Roman Urdu version of each of the 220 English questions (200 test, 20 pilot). An LLM writes the draft and a native speaker verifies every one, as the proposal requires. The English files of spec 01 are not changed.

## Input

| Item | Value |
|---|---|
| Questions | `data/benchmark/test_en.csv` and `pilot_en.csv` from spec 01 |
| Draft writer | Claude Fable 5.2 (`claude-fable-5-2`) |
| First reviewer | the project owner, a native Urdu speaker, checks all 220 |
| Second reviewer | another native speaker, checks a sample of 52 test questions |

The drafts were written once and not by a script, so that step cannot be rerun. The saved draft file is the record. No API call is made in this spec.

## Rules

1. **Meaning.** The Roman Urdu question asks for exactly what the English one asks: same items, same conditions, same order. Nothing is added, explained or made clearer. An unclear English question stays unclear.
2. **Natural Roman Urdu.** Everyday Urdu in Latin letters, the way Pakistani speakers type in chat. English words stay where speakers normally use them (student, flight, airline, id, code). No Urdu script and no accents: plain ASCII only.
3. **Values stay as written.** Text in quotes, numbers, codes and names of people, places and companies are copied from the English with the same spelling and case. Words that point to a database value keep their English form too (French stays French). Finding the right value is then equally hard in both languages, so the comparison measures language and not transliteration.
4. **One spelling per word.** Roman Urdu has no standard spelling. The drafts use one spelling for each word (hai, hain, nahi, kya, kaun, mulk, sheher, zaban, tadaad). Spelling variation is studied on its own with the 20 spelling variant questions, not here.
5. **Source typos.** An obvious typo in the English ("cartools") is translated by its intended meaning. The English file keeps the typo.
6. **No leakage.** The draft writer sees the English question and the database name only. Gold SQL and schemas are not looked at, so no hint about the answer can enter the wording.
7. **Automatic checks.** Every draft and every final text must be non-empty, plain printable ASCII, and hold the same quoted values and numbers as the English.
8. **Owner review.** The owner reads all 220 rows in `review_owner.csv`. The `final_ur` column starts as a copy of the draft. The owner corrects it where needed and types `yes` in `reviewed`. A row counts only when it is marked `yes` and passes rule 7.
9. **Second check.** After the owner review is complete, 13 test questions per level (52 in total) are drawn with seed 42 into `review_second.csv`. The second speaker answers `yes` or `no` in `meaning_ok` (same meaning as the English) and in `natural` (reads like real Roman Urdu), and may add a suggestion. The sheet is created only after the owner review, so the owner does not know the sample while correcting.
10. **Agreement figure.** The share of the 52 sampled questions with `meaning_ok` = `yes`, reported with a 95% interval. The share judged natural is reported next to it. The text the second speaker saw is stored in `checked_ur`, so the figure stays valid if a row is fixed later.
11. **Disagreements.** For every `no`, the owner decides and, if needed, corrects `final_ur` in `review_owner.csv` with a short note. Then the command is run again.
12. **Release.** `pilot_ur.csv` is written when the owner review is complete. `test_ur.csv` is written only when the second check is complete as well. The main experiment needs `test_ur.csv`, so it cannot start on unverified text.

## Output

Working files live in `data/translation/` and are committed, since they are the record of the human work.

| File | Rows | Content |
|---|---|---|
| `draft_ur.csv` | 220 | `qid` and `draft_ur`, the LLM draft, never edited |
| `review_owner.csv` | 220 | `qid`, `db_id`, `question_en`, `final_ur`, `reviewed`, `note` |
| `review_second.csv` | 52 | `qid`, `db_id`, `question_en`, `checked_ur`, `meaning_ok`, `natural`, `suggestion` |

Final files go to `data/benchmark/`.

| File | Rows | Content |
|---|---|---|
| `pilot_ur.csv` | 20 | same rows and columns as `pilot_en.csv`, with `question` in Roman Urdu |
| `test_ur.csv` | 200 | same rows, columns and run order as `test_en.csv`, with `question` in Roman Urdu |
| `translation_manifest.json` | | draft model, checksum of the drafts, number of final texts that differ from the draft, second check counts |

## Acceptance checks

Each one is an automated test.

- Every one of the 220 questions has exactly one draft, and every draft passes rule 7.
- The check of rule 7 catches a missing quoted value, a changed number, non-ASCII text and an empty text.
- The command never overwrites a review sheet that already exists.
- Final files are not written while a row is unreviewed or fails rule 7.
- `test_ur.csv` is not written before the second check is complete.
- The second check sample holds 13 test questions per level and is the same on every run.
- The Roman Urdu files equal the English files in everything except `question`.
- Review sheets saved by Excel (semicolon separator, byte order mark) are still read correctly.

## Decisions beyond the proposal

The proposal says an LLM drafts the Roman Urdu and a native speaker corrects it. These choices fill the gaps and belong in the report.

- The drafts come from Claude Fable 5.2. This is not the model under test (Claude Sonnet 5.5), but it is from the same model family.
- Rule 3, values keep their English form.
- Rule 4, one spelling per word.
- Rule 9, the size and design of the second check: 13 per level, test questions only.
- Rule 10, agreement is the share accepted by the second speaker. It is not corrected for chance, because the two reviewers do not rate the same thing independently.
- Rule 12, the release gate.

## Review record

Counts are in `translation_manifest.json` and the notebook. This section keeps the decisions behind them.

- The owner reviewed all 220 rows and corrected 21.
- The second speaker judged all 52 sampled questions correct in meaning, and 50 natural. T115 and T200 were judged not natural.
- The second speaker proposed a new wording for 5 rows. The owner adopted 4 of them as proposed (T115, T146, T147, T148). The T200 proposal dropped the condition "who have likes", so the final T200 text uses the proposed phrasing with that condition put back. It was written after the second check, so the second speaker did not judge it.
- Rule 4 was applied to two reviewed texts: `jin ke` is written `jiske` in P06 and `jinke` in T146.

## Known limits

- The owner corrects a draft and does not translate from scratch. Reading a draft first can pull the reviewer towards its wording.
- LLM wording may be easier for another LLM to read than text typed by real users. The human review reduces this but cannot rule it out.

## Out of scope

- The 20 spelling variant questions (analysis step).
- The demo's Roman Urdu shop questions.
- Any call to the Claude API.

## How to run

```powershell
conda activate ai-agents
python -m text2sql.translation
pytest
```

The command is safe to run at any time. It reports how far the review is and does the next step that is possible.

1. First run: creates `review_owner.csv`.
2. Owner opens `data/translation/review_owner.csv` in Excel, corrects `final_ur` where needed, types `yes` in `reviewed` for every row, saves as CSV.
3. Next run: writes `pilot_ur.csv` and creates `review_second.csv`.
4. Second speaker fills `meaning_ok` and `natural` with `yes` or `no` for all 52 rows.
5. Last run: writes `test_ur.csv` and `translation_manifest.json`.
