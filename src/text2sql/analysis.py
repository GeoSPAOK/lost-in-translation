"""Specs 08 and 11: error analysis. Failed runs are laid out with their evidence and judged by a human."""

import argparse
from collections import Counter

import pandas as pd

from text2sql.agent import read_runs, tidy
from text2sql.config import ANALYSIS_DIR, BENCHMARK_DIR, LANGUAGES, RAW_DIR, RESULTS_DIR, RUNS_DIR, SEED
from text2sql.db import result_text, run_query
from text2sql.spider import database_path
from text2sql.translation import CSV_FORMAT, read_sheet

# The causes a failure can get, in the order they are tried. The spec explains each one
CAUSES = ("broken by retry", "gold in doubt", "misunderstood Roman Urdu", "ambiguous question", "wrong table", "wrong column", "wrong value", "wrong logic", "other")
FAILURES_PER_LANGUAGE = 20
KEY = ["qid", "language", "mode"]
EVIDENCE = ["db_id", "difficulty", "question_en", "question_asked", "gold_sql", "final_sql", "gold_result", "final_result", "first_sql", "first_statement_right", "right_in_other_language"]
SUGGESTED = ["suggested_cause", "reason"]
# The three columns that hold the human judgement
JUDGED = ["cause", "reviewed", "note"]
# Spec 11: what the owner may say about a gold SQL, and the columns that hold it
GOLD_VERDICTS = ("right", "wrong", "ambiguous")
GOLD_JUDGED = ["gold_verdict", "reviewed", "note"]
# The scored logs whose wrong runs put a question on the gold review sheet of its split
GOLD_LOGS = {"test": ("test", "test_verified"), "pilot": ("pilot", "pilot_verified", "pilot_verified_opus", "pilot_checked")}


def failure_sample(scores, per_language=FAILURES_PER_LANGUAGE, seed=SEED):
    """Draw failed runs at random: the same number per language, and a question at most once per language."""
    failed = scores[~scores["correct"]]
    drawn = [failed[failed["language"] == language].sample(frac=1, random_state=seed).drop_duplicates("qid").head(per_language) for language in LANGUAGES]
    return pd.concat(drawn).sort_values(["qid", "language"]).reset_index(drop=True)


def failure_evidence(sample, scores, split="test", name=None, benchmark_dir=BENCHMARK_DIR, runs_dir=RUNS_DIR, raw_dir=RAW_DIR):
    """One row per sampled failure with what a reader needs to judge it: the question, both statements and both results."""
    english = pd.read_csv(benchmark_dir / f"{split}_en.csv").set_index("qid")
    runs = {(run["qid"], run["language"], run["mode"]): run for run in read_runs(name or split, runs_dir)}
    right = scores.set_index(KEY)["correct"]
    rows = []
    for row in sample.itertuples():
        run, path = runs[row.qid, row.language, row.mode], database_path(row.db_id, raw_dir)
        other = next(language for language in LANGUAGES if language != row.language)
        # A result is shown on one line, so the sheet stays one row per failure in Excel
        shown = {f"{part}_result": result_text(run_query(path, sql)).replace("\n", " || ") for part, sql in (("gold", english.loc[row.qid, "gold_sql"]), ("final", run["sql"]))}
        rows.append(
            {
                **{field: getattr(row, field) for field in (*KEY, "db_id", "difficulty")},
                "question_en": english.loc[row.qid, "question"],
                "question_asked": run["question"],
                "gold_sql": english.loc[row.qid, "gold_sql"],
                "final_sql": run["sql"],
                **shown,
                # The first statement is shown only when a retry replaced it
                "first_sql": run["attempts"][0]["sql"] if len(run["attempts"]) > 1 else "",
                "first_statement_right": "yes" if row.first_correct else "no",
                "right_in_other_language": "yes" if right[row.qid, other, row.mode] else "no",
            }
        )
    return pd.DataFrame(rows)


def label_table(sheet_path):
    """Read the label sheet and list, per row, what still keeps it from being a finished label."""
    table = read_sheet(sheet_path)
    table[JUDGED] = table[JUDGED].apply(lambda column: column.str.strip())
    table["reviewed"] = table["reviewed"].str.lower() == "yes"
    unknown = ~table["cause"].isin(CAUSES)
    # Only a Roman Urdu question can be misread as Roman Urdu
    misplaced = (table["cause"] == "misunderstood Roman Urdu") & (table["language"] != "ur")
    table["problems"] = unknown.map({True: "cause is not in the list", False: ""}) + misplaced.map({True: "this cause needs a Roman Urdu question", False: ""})
    return table


def main(analysis_dir=ANALYSIS_DIR, results_dir=RESULTS_DIR, per_language=FAILURES_PER_LANGUAGE, **folders):
    """Do the next step of the error analysis that is possible and report how far it is."""
    sheet_path, suggestion_path = analysis_dir / "failure_labels.csv", analysis_dir / "failure_suggestions.csv"
    scores = pd.read_csv(results_dir / "test_scores.csv")
    sample = failure_sample(scores, per_language)
    if not sheet_path.exists():
        if not suggestion_path.exists():
            print(f"Next: {suggestion_path.name} is missing. It holds one suggested cause for each of the {len(sample)} sampled failures.")
            return
        suggestions = read_sheet(suggestion_path)[[*KEY, *SUGGESTED]]
        sheet = failure_evidence(sample, scores, **folders).merge(suggestions, on=KEY, how="left", validate="one_to_one")
        if sheet["suggested_cause"].isna().any() or not sheet["suggested_cause"].isin(CAUSES).all():
            raise SystemExit(f"{suggestion_path.name} must give a cause from the list for every sampled failure.")
        # The sheet holds human work, so it is written once and never overwritten
        sheet.assign(cause=sheet["suggested_cause"], reviewed="", note="")[[*KEY, *EVIDENCE, *SUGGESTED, *JUDGED]].to_csv(sheet_path, **CSV_FORMAT)

    table = label_table(sheet_path)
    if list(map(tuple, table[KEY].to_numpy())) != list(map(tuple, sample[KEY].to_numpy())):
        raise SystemExit(f"{sheet_path.name} does not hold the sampled failures any more. Restore its rows and their order.")
    print(f"Error analysis: {table['reviewed'].sum()} of {len(table)} failures marked yes, {(table['cause'] != table['suggested_cause']).sum()} changed from the suggestion.")
    failing = table.loc[table["problems"] != "", [*KEY, "problems"]]
    if len(failing):
        print("Rows that fail the checks:", failing.to_string(index=False), sep="\n")
    if len(failing) or not table["reviewed"].all():
        print(f"Next: finish {sheet_path.name}, then run this command again. Causes: {', '.join(CAUSES)}.")
        return

    causes = table[[*KEY, "db_id", "difficulty", "first_statement_right", "right_in_other_language", "suggested_cause", "cause", "note"]]
    causes.to_csv(results_dir / "failure_causes.csv", **CSV_FORMAT)
    counts = pd.crosstab(causes["cause"], causes["language"].map(LANGUAGES)).reindex(CAUSES, fill_value=0)
    print(counts[counts.sum(axis=1) > 0].to_string())
    print(f"Wrote failure_causes.csv with {len(causes)} labelled failures.")


def gold_sheet(split="test", logs=None, analysis_dir=ANALYSIS_DIR, results_dir=RESULTS_DIR, benchmark_dir=BENCHMARK_DIR, runs_dir=RUNS_DIR, raw_dir=RAW_DIR):
    """Spec 11: write the gold review sheet of a split once, then read it and list what each row still lacks."""
    path, logs = analysis_dir / f"gold_review_{split}.csv", logs or GOLD_LOGS[split]
    if not path.exists():
        scores = pd.concat([pd.read_csv(results_dir / f"{name}_scores.csv") for name in logs])
        final = {(run["qid"], run["language"], run["mode"]): tidy(run["sql"]) for name in logs for run in read_runs(name, runs_dir)}
        english, urdu = (pd.read_csv(benchmark_dir / f"{split}_{language}.csv").set_index("qid") for language in LANGUAGES)
        cause_path = results_dir / "failure_causes.csv"
        causes = pd.read_csv(cause_path).groupby("qid")["cause"].agg(lambda found: ", ".join(sorted(set(found)))) if cause_path.exists() else {}
        rows = []
        for qid, runs in scores.groupby("qid"):
            failed = runs[~runs["correct"]]
            if failed.empty:
                continue
            about, db_path = english.loc[qid], database_path(english.loc[qid, "db_id"], raw_dir)
            # The wrong statement that was sent most often stands for the others
            sent = Counter(final[key] for key in zip(failed["qid"], failed["language"], failed["mode"]) if final[key]).most_common(1)
            statements = {"gold": about["gold_sql"], "agent": sent[0][0] if sent else ""}
            shown = {f"{part}_result": result_text(run_query(db_path, sql)).replace("\n", " || ") if sql else "" for part, sql in statements.items()}
            rows.append(
                {
                    **{"qid": qid, "db_id": about["db_id"], "difficulty": about["difficulty"], "question_en": about["question"], "question_ur": urdu.loc[qid, "question"]},
                    **{"gold_sql": statements["gold"], "gold_result": shown["gold_result"], "wrong_runs": f"{len(failed)} of {len(runs)}"},
                    **{"agent_sql": statements["agent"], "agent_result": shown["agent_result"], "causes_spec_08": causes.get(qid, "")},
                    **dict.fromkeys(GOLD_JUDGED, ""),
                }
            )
        # The sheet holds human work, so it is written once and never overwritten
        pd.DataFrame(rows).to_csv(path, **CSV_FORMAT)

    table = read_sheet(path)
    table[GOLD_JUDGED] = table[GOLD_JUDGED].apply(lambda column: column.str.strip())
    table["gold_verdict"], table["reviewed"] = table["gold_verdict"].str.lower(), table["reviewed"].str.lower() == "yes"
    table["problems"] = (~table["gold_verdict"].isin(GOLD_VERDICTS)).map({True: f"gold_verdict must be one of: {', '.join(GOLD_VERDICTS)}", False: ""})
    return table


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Error analysis of spec 08, or the gold review of spec 11. Calls no API.")
    parser.add_argument("--gold", action="store_true", help="spec 11: write the gold review sheet when it is missing and report how far it is")
    if parser.parse_args().gold:
        for split in GOLD_LOGS:
            sheet = gold_sheet(split)
            done = sheet["reviewed"] & (sheet["problems"] == "")
            print(f"Gold review of the {split} questions: {done.sum()} of {len(sheet)} have a verdict and are marked yes.")
            print(sheet.loc[done, "gold_verdict"].value_counts().to_string() if done.all() else "Verdicts are optional: the sheets list evidence and feed no result (spec 11, Decision record).")
    else:
        main()
