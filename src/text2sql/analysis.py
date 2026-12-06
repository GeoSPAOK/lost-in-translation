"""Spec 08: error analysis. A sample of failed runs is laid out with its evidence and labelled by cause by a human."""

import pandas as pd

from text2sql.agent import read_runs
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


if __name__ == "__main__":
    main()
