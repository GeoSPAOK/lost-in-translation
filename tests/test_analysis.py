"""Tests for the error analysis of spec 08. Everything runs on a small made-up project, without the API."""

import json
import sqlite3
from contextlib import closing

import pandas as pd
import pytest

from text2sql.analysis import CAUSES, GOLD_LOGS, KEY, failure_evidence, failure_sample, gold_sheet, label_table, main
from text2sql.config import ANALYSIS_DIR, LANGUAGES, RESULTS_DIR
from text2sql.spider import database_path
from text2sql.translation import read_sheet

GOLD = "SELECT name FROM items WHERE price > 500"
WRONG = "SELECT name FROM items"


def make_project(folder, questions=6):
    """Tiny fake project: one database, a benchmark, a run log and its scores. Odd questions fail in every run."""
    path = database_path("shop", folder / "raw")
    path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE items (name TEXT, price REAL)")
        connection.executemany("INSERT INTO items VALUES (?, ?)", [("shirt", 1200.0), ("cap", 300.0)])
        connection.commit()
    for name in ("benchmark", "results", "analysis", "runs/test"):
        (folder / name).mkdir(parents=True)
    qids = [f"T{number:03d}" for number in range(1, questions + 1)]
    pd.DataFrame({"qid": qids, "db_id": "shop", "difficulty": "easy", "question": [f"Which items cost more than 500, list {qid}?" for qid in qids], "gold_sql": GOLD}).to_csv(folder / "benchmark" / "test_en.csv", index=False)
    runs, scores = [], []
    for number, qid in enumerate(qids, start=1):
        for language in LANGUAGES:
            for mode in ("single", "correction"):
                failed = number % 2 == 1
                # A failed correction run first sent the right statement and then replaced it
                attempts = [{"sql": GOLD}, {"sql": WRONG}] if failed and mode == "correction" else [{"sql": WRONG if failed else GOLD}]
                runs.append({"qid": qid, "language": language, "mode": mode, "db_id": "shop", "question": f"{LANGUAGES[language]} wording of {qid}", "attempts": attempts, "sql": attempts[-1]["sql"]})
                scores.append({"qid": qid, "language": language, "mode": mode, "db_id": "shop", "difficulty": "easy", "first_correct": attempts[0]["sql"] == GOLD, "correct": not failed})
    (folder / "runs" / "test" / "runs.jsonl").write_text("".join(json.dumps(run) + "\n" for run in runs), encoding="utf-8")
    scores = pd.DataFrame(scores)
    scores.to_csv(folder / "results" / "test_scores.csv", index=False)
    return scores, {"analysis_dir": folder / "analysis", "results_dir": folder / "results", "benchmark_dir": folder / "benchmark", "runs_dir": folder / "runs", "raw_dir": folder / "raw"}


def test_sample_holds_failed_runs_with_each_question_once_per_language(tmp_path):
    scores, _ = make_project(tmp_path, questions=12)
    sample = failure_sample(scores, per_language=4)
    assert not sample["correct"].any() and sample.groupby("language").size().to_dict() == {"en": 4, "ur": 4}
    assert not sample.duplicated(["qid", "language"]).any() and list(sample["qid"]) == sorted(sample["qid"])
    assert failure_sample(scores, per_language=4).equals(sample) and not failure_sample(scores, per_language=4, seed=7).equals(sample)
    # With fewer failed questions than asked for, every one of them is taken once
    assert failure_sample(scores, per_language=20).groupby("language")["qid"].nunique().to_dict() == {"en": 6, "ur": 6}


def test_evidence_shows_both_statements_and_both_results(tmp_path):
    scores, folders = make_project(tmp_path)
    folders = {name: folders[name] for name in ("benchmark_dir", "runs_dir", "raw_dir")}
    sample = scores[(scores["qid"] == "T001") & (scores["language"] == "ur")]
    single, correction = failure_evidence(sample, scores, **folders).set_index("mode").loc[["single", "correction"]].to_dict("records")
    assert (single["question_en"], single["question_asked"]) == ("Which items cost more than 500, list T001?", "Roman Urdu wording of T001")
    assert (single["gold_sql"], single["final_sql"], single["first_sql"]) == (GOLD, WRONG, "")
    assert (single["gold_result"], single["final_result"]) == ("Rows: 1 || name || shirt", "Rows: 2 || name || shirt || cap")
    # The first statement is shown only when a retry replaced it
    assert (correction["first_sql"], correction["first_statement_right"], single["first_statement_right"]) == (GOLD, "yes", "no")
    assert single["right_in_other_language"] == "no"


def test_main_writes_the_sheet_once_and_the_causes_when_all_rows_are_judged(tmp_path, capsys):
    scores, folders = make_project(tmp_path)
    sheet_path, causes_path = folders["analysis_dir"] / "failure_labels.csv", folders["results_dir"] / "failure_causes.csv"
    main(**folders)
    assert "failure_suggestions.csv is missing" in capsys.readouterr().out and not sheet_path.exists()

    sample = failure_sample(scores)
    sample[KEY].assign(suggested_cause="wrong logic", reason="Returns every item.").to_csv(folders["analysis_dir"] / "failure_suggestions.csv", index=False)
    main(**folders)
    sheet = read_sheet(sheet_path)
    assert len(sheet) == 6 and set(sheet["cause"]) == {"wrong logic"} and set(sheet["reviewed"]) == {""} and not causes_path.exists()
    assert "0 of 6 failures marked yes" in capsys.readouterr().out

    # The owner changes one cause and marks half of the rows: nothing is overwritten and nothing is final yet
    sheet.loc[0, "cause"], sheet.loc[:2, "reviewed"] = "gold in doubt", "yes"
    sheet.to_csv(sheet_path, index=False)
    main(**folders)
    assert read_sheet(sheet_path).equals(sheet) and not causes_path.exists()
    assert "3 of 6 failures marked yes, 1 changed from the suggestion" in capsys.readouterr().out

    sheet["reviewed"] = "Yes"
    sheet.to_csv(sheet_path, index=False)
    main(**folders)
    causes = pd.read_csv(causes_path)
    assert len(causes) == 6 and causes["cause"].value_counts().to_dict() == {"wrong logic": 5, "gold in doubt": 1}
    assert "Wrote failure_causes.csv with 6 labelled failures" in capsys.readouterr().out


def test_a_cause_outside_the_list_or_in_the_wrong_language_is_reported(tmp_path, capsys):
    scores, folders = make_project(tmp_path)
    failure_sample(scores)[KEY].assign(suggested_cause="other", reason="").to_csv(folders["analysis_dir"] / "failure_suggestions.csv", index=False)
    main(**folders)
    sheet_path = folders["analysis_dir"] / "failure_labels.csv"
    sheet = read_sheet(sheet_path).assign(reviewed="yes")
    english, urdu = sheet.index[sheet["language"] == "en"][0], sheet.index[sheet["language"] == "ur"][0]
    sheet.loc[english, "cause"], sheet.loc[urdu, "cause"] = "misunderstood Roman Urdu", "typo"
    sheet.to_csv(sheet_path, index=False)
    problems = label_table(sheet_path)["problems"]
    assert (problems[english], problems[urdu]) == ("this cause needs a Roman Urdu question", "cause is not in the list") and (problems != "").sum() == 2
    main(**folders)
    assert "Rows that fail the checks" in capsys.readouterr().out and not (folders["results_dir"] / "failure_causes.csv").exists()

    # A sheet that lost a row is refused
    sheet.iloc[1:].to_csv(sheet_path, index=False)
    with pytest.raises(SystemExit, match="does not hold the sampled failures"):
        main(**folders)


def test_real_suggestions_cover_the_sampled_failures():
    if not (ANALYSIS_DIR / "failure_suggestions.csv").exists():
        pytest.skip("The suggestions of spec 08 are not written yet")
    sample = failure_sample(pd.read_csv(RESULTS_DIR / "test_scores.csv"))
    suggestions = read_sheet(ANALYSIS_DIR / "failure_suggestions.csv")
    assert len(sample) == 40 and sample.groupby("language").size().to_dict() == {"en": 20, "ur": 20}
    assert suggestions[KEY].to_numpy().tolist() == sample[KEY].to_numpy().tolist()
    assert suggestions["suggested_cause"].isin(CAUSES).all() and (suggestions["reason"].str.len() > 20).all()


def test_real_labels_are_complete_and_equal_the_result_file():
    if not (RESULTS_DIR / "failure_causes.csv").exists():
        pytest.skip("The labels of spec 08 are not complete yet")
    labels, causes = label_table(ANALYSIS_DIR / "failure_labels.csv"), pd.read_csv(RESULTS_DIR / "failure_causes.csv")
    assert len(labels) == 40 and labels["reviewed"].all() and (labels["problems"] == "").all()
    assert causes[[*KEY, "cause"]].to_numpy().tolist() == labels[[*KEY, "cause"]].to_numpy().tolist()


def test_gold_sheet_lists_each_failed_question_once_and_is_never_overwritten(tmp_path):
    _, folders = make_project(tmp_path)
    english = pd.read_csv(folders["benchmark_dir"] / "test_en.csv")
    english.assign(question=english["qid"].map("Sawal {}".format)).to_csv(folders["benchmark_dir"] / "test_ur.csv", index=False)
    sheet = gold_sheet("test", logs=("test",), **folders)
    assert list(sheet["qid"]) == ["T001", "T003", "T005"] and (sheet["wrong_runs"] == "4 of 4").all()
    first = sheet.iloc[0]
    assert (first["gold_sql"], first["agent_sql"], first["question_ur"]) == (GOLD, WRONG, "Sawal T001")
    assert (first["gold_result"], first["agent_result"]) == ("Rows: 1 || name || shirt", "Rows: 2 || name || shirt || cap")
    # No verdict is suggested: every row waits for the owner
    assert not sheet["reviewed"].any() and (sheet["gold_verdict"] == "").all() and (sheet["problems"] != "").all()

    # The owner fills two rows. Reading the sheet again keeps them and reports what is still open
    path = folders["analysis_dir"] / "gold_review_test.csv"
    filled = read_sheet(path)
    filled.loc[:1, ["gold_verdict", "reviewed", "note"]] = [["Wrong ", "yes", "the gold SQL skips a column"], ["maybe", "YES", ""]]
    filled.to_csv(path, index=False)
    again = gold_sheet("test", logs=("test",), **folders)
    assert list(again["gold_verdict"]) == ["wrong", "maybe", ""] and list(again["reviewed"]) == [True, True, False]
    assert list(again["problems"] == "") == [True, False, False] and again.loc[0, "note"] == "the gold SQL skips a column"


def test_real_gold_sheets_hold_every_question_a_logged_run_got_wrong():
    for split, logs in GOLD_LOGS.items():
        failed = pd.concat([pd.read_csv(RESULTS_DIR / f"{name}_scores.csv") for name in logs]).query("not correct")
        assert list(gold_sheet(split)["qid"]) == sorted(failed["qid"].unique())
