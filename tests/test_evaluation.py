"""Tests for the evaluation of specs 05 and 06. Everything runs on small databases built here, no API is called."""

import json
import sqlite3
from contextlib import closing

import pandas as pd
import pytest

from text2sql.config import LANGUAGES, MODES, VERIFIER_MODES
from text2sql.db import run_query
from text2sql.evaluation import VERIFIER_TESTS, accuracy, comparisons, paired_test, same_result, score_runs
from text2sql.spider import database_path

GOLD = "SELECT name, price FROM items ORDER BY price"
RIGHT = "SELECT price, name FROM items ORDER BY price"
WRONG = "SELECT name FROM items"
BROKEN = "SELECT colour FROM items"
NO_ROWS = "SELECT name FROM items WHERE price > 9999"


@pytest.fixture
def world(tmp_path):
    """One small shop database, a two question benchmark and a helper that writes a run log."""
    path = database_path("shop", tmp_path / "raw")
    path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE items (name TEXT, price REAL)")
        connection.executemany("INSERT INTO items VALUES (?, ?)", [("shirt", 1200.0), ("cap", 300.0)])
        connection.commit()
    (tmp_path / "benchmark").mkdir()
    questions = [{"qid": "M1", "db_id": "shop", "gold_sql": GOLD}, {"qid": "M2", "db_id": "shop", "gold_sql": NO_ROWS}]
    pd.DataFrame(questions).to_csv(tmp_path / "benchmark" / "mini_en.csv", index=False)

    def write_log(runs):
        """Write runs given as (qid, language, mode, statements) the way the agent logs them."""
        lines = []
        for qid, language, mode, statements, *verdicts in runs:
            results = [run_query(path, sql) if sql else {"status": "no_sql", "rows": []} for sql in statements]
            attempts = [{"sql": sql, "status": got["status"], "rows": len(got["rows"]), "input_tokens": 1000, "output_tokens": 100, "llm_seconds": 2.0, "sql_seconds": 0.5} for sql, got in zip(statements, results)]
            # A run of spec 06 also names the verdict on each statement, None where no verdict was asked
            for attempt, verdict in zip(attempts, verdicts[0] if verdicts else []):
                attempt["review"] = {"verdict": verdict, "input_tokens": 1500, "output_tokens": 200, "llm_seconds": 3.0} if verdict else None
            lines.append({"qid": qid, "language": language, "mode": mode, "db_id": "shop", "difficulty": "easy", "status": attempts[-1]["status"], "lessons_used": ["a lesson"] * (mode == "reflexion"), "attempts": attempts, "lesson": None})
        (tmp_path / "runs" / "mini").mkdir(parents=True, exist_ok=True)
        (tmp_path / "runs" / "mini" / "runs.jsonl").write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
        return score_runs("mini", benchmark_dir=tmp_path / "benchmark", runs_dir=tmp_path / "runs", raw_dir=tmp_path / "raw")

    return write_log


def test_results_match_whatever_the_column_and_row_order():
    gold = [("shirt", 1200.0), ("cap", 300.0), ("cap", 300.0)]
    assert same_result(gold, [(300, "cap"), (1200, "shirt"), (300, "cap")])
    assert same_result([], [])
    # Two columns with the same values can still only pair one way
    assert same_result([(1, 2), (2, 1)], [(2, 1), (1, 2)])
    assert not same_result([(1, 2), (2, 1)], [(1, 1), (2, 2)])


def test_results_differ_when_rows_or_columns_do():
    gold = [("shirt", 1200.0), ("cap", 300.0)]
    assert not same_result(gold, [("shirt", 1200.0)])
    assert not same_result(gold, [("shirt", 1200.0), ("shirt", 1200.0)])
    assert not same_result(gold, [("shirt", 1200.0), ("cap", 301.0)])
    assert not same_result(gold, [("shirt", 1200.0, 1), ("cap", 300.0, 2)])
    assert not same_result(gold, [])
    assert not same_result(gold, [("Shirt", 1200.0), ("cap", 300.0)])


def test_row_order_counts_only_when_asked():
    gold = [("cap", 300.0), ("shirt", 1200.0)]
    swapped = [(1200.0, "shirt"), (300.0, "cap")]
    assert same_result(gold, swapped)
    assert not same_result(gold, swapped, ordered=True)
    assert same_result(gold, [(300.0, "cap"), (1200.0, "shirt")], ordered=True)


def test_a_run_is_scored_on_its_final_statement(world):
    scores = world(
        [
            ("M1", "en", "single", [RIGHT]),
            ("M1", "en", "correction", [NO_ROWS, RIGHT]),
            ("M1", "ur", "single", [WRONG]),
            ("M1", "ur", "correction", [RIGHT.replace("ORDER BY price", "ORDER BY price DESC")]),
            ("M2", "en", "single", [NO_ROWS]),
            ("M2", "en", "correction", [NO_ROWS, WRONG]),
        ]
    ).set_index(["qid", "language", "mode"])
    assert scores["correct"].tolist() == [True, True, False, False, True, False]
    assert scores["first_correct"].tolist() == [True, False, False, False, True, True]
    assert scores["attempts"].tolist() == [1, 2, 1, 1, 1, 2]
    assert scores["gold_empty"].tolist() == [False, False, False, False, True, True]
    assert scores["valid"].all() and scores["replayed"].all()
    # Two attempts cost twice the tokens and the time of one
    assert scores.loc[("M1", "en", "correction"), ["input_tokens", "output_tokens", "seconds"]].tolist() == [2000, 200, 5.0]
    assert scores.loc[("M1", "en", "single"), "cost_usd"] == pytest.approx(0.003)


def test_a_run_without_a_working_statement_is_wrong(world):
    scores = world([("M1", "en", "single", [BROKEN]), ("M1", "ur", "single", [None]), ("M2", "en", "reflexion", [BROKEN, None])])
    assert not scores["correct"].any() and not scores["first_correct"].any() and not scores["valid"].any()
    assert scores["status"].tolist() == ["error", "no_sql", "no_sql"]
    assert scores["lessons"].tolist() == [0, 0, 1]


def test_a_gold_statement_that_fails_stops_the_scoring(world, tmp_path):
    pd.DataFrame([{"qid": "M1", "db_id": "shop", "gold_sql": BROKEN}]).to_csv(tmp_path / "benchmark" / "mini_en.csv", index=False)
    with pytest.raises(ValueError, match="gold SQL of M1"):
        world([("M1", "en", "single", [RIGHT])])


def test_paired_test_gives_the_exact_mcnemar_p_value():
    first = pd.Series([True] * 9 + [False] * 1 + [True] * 5 + [False] * 5)
    second = pd.Series([False] * 9 + [True] * 1 + [True] * 5 + [False] * 5)
    result = paired_test(first, second)
    assert (result["first higher"], result["second higher"]) == (9, 1)
    # Two-sided exact binomial: 2 * (1 + 10) / 2**10
    assert result["p"] == pytest.approx(22 / 1024)
    assert paired_test(first, first) == {"first higher": 0, "second higher": 0, "p": 1.0}
    assert paired_test(pd.Series([True] * 5), pd.Series([False] * 5))["p"] == pytest.approx(0.0625)


def test_accuracy_and_the_planned_comparisons():
    # English is right on 8 of 10 questions in every mode, Roman Urdu on 4, 6 and 8
    right = {"en": {mode: 8 for mode in MODES}, "ur": {"single": 4, "correction": 6, "reflexion": 8}}
    rows = [{"qid": f"Q{number}", "language": language, "mode": mode, "correct": number < right[language][mode]} for language in LANGUAGES for mode in MODES for number in range(10)]
    scores = pd.DataFrame(rows)

    table = accuracy(scores, ["language", "mode"])
    assert table["accuracy"].tolist() == [0.8, 0.8, 0.8, 0.4, 0.6, 0.8]
    assert ((table["low"] < table["accuracy"]) & (table["accuracy"] < table["high"])).all()

    tests = comparisons(scores).set_index("comparison")
    assert tests["kind"].value_counts().to_dict() == {"mode gain": 6, "language gap": 3, "gap change": 2}
    assert tests.loc["single: English minus Roman Urdu", ["difference", "first higher", "second higher"]].tolist() == pytest.approx([0.4, 4, 0])
    assert tests.loc["single: English minus Roman Urdu", "p"] == pytest.approx(0.125)
    assert tests.loc["Roman Urdu: reflexion minus single", "difference"] == pytest.approx(0.4)
    assert tests.loc["English: correction minus single", "p"] == 1.0
    # The gap of 4 questions in single is gone in reflexion
    assert tests.loc["gap in single minus gap in reflexion", ["difference", "first higher", "second higher"]].tolist() == pytest.approx([0.4, 4, 0])
    assert (tests["p_holm"] >= tests["p"]).all() and (tests["p_holm"] <= 1).all()
    assert tests["p_holm"].min() == pytest.approx(min(1.0, 0.125 * 11))


# Spec 06: the verifier


def test_a_verifier_run_counts_its_verdicts(world):
    scores = world(
        [
            ("M1", "en", "verified", [RIGHT], ["accept"]),
            ("M1", "ur", "verified", [WRONG, RIGHT], ["reject", "accept"]),
            ("M1", "en", "verified_reflexion", [RIGHT, RIGHT + " ;"], ["reject", None]),
            ("M1", "ur", "verified_reflexion", [BROKEN, WRONG, RIGHT], [None, "reject", None]),
        ]
    ).set_index(["language", "mode"])
    assert scores["reviews"].tolist() == [1, 2, 1, 1]
    assert scores["first_verdict"].tolist() == ["accept", "reject", "reject", "none"]
    # Only the third run ended on a rejected statement that was sent again
    assert scores["kept"].tolist() == [False, False, True, False]
    assert scores["first_correct"].tolist() == [True, False, True, False] and scores["correct"].all()
    # One statement and one verdict: the tokens, the seconds and the cost of both requests
    assert scores.loc[("en", "verified"), ["input_tokens", "output_tokens", "seconds"]].tolist() == [2500, 300, 5.5]
    assert scores.loc[("en", "verified"), "cost_usd"] == pytest.approx(0.008)
    # A log of the first experiment keeps the columns of spec 05
    assert "reviews" not in world([("M1", "en", "single", [RIGHT])]).columns


def test_the_planned_tests_of_the_verifier_experiment():
    modes = [*MODES, *VERIFIER_MODES]
    # English is right on 8 of 10 questions in every mode, Roman Urdu on fewer in three modes
    right = {"en": dict.fromkeys(modes, 8), "ur": {"single": 4, "correction": 6, "reflexion": 8, "verified": 8, "verified_reflexion": 6}}
    rows = [{"qid": f"Q{number}", "language": language, "mode": mode, "correct": number < right[language][mode]} for language in LANGUAGES for mode in modes for number in range(10)]
    scores = pd.DataFrame(rows)

    # With all five modes in the scores, the default is still the eleven tests of spec 05
    assert comparisons(scores).equals(comparisons(scores[scores["mode"].isin(MODES)]))

    tests = comparisons(scores, **VERIFIER_TESTS).set_index("comparison")
    assert tests["kind"].value_counts().to_dict() == {"mode gain": 8, "language gap": 2, "gap change": 2}
    assert tests.loc["verified: English minus Roman Urdu", ["difference", "p"]].tolist() == pytest.approx([0.0, 1.0])
    assert tests.loc["Roman Urdu: verified minus single", ["difference", "first higher", "second higher", "p"]].tolist() == pytest.approx([0.4, 4, 0, 0.125])
    assert tests.loc["Roman Urdu: verified minus correction", "difference"] == pytest.approx(0.2)
    assert tests.loc["Roman Urdu: verified_reflexion minus verified", "difference"] == pytest.approx(-0.2)
    assert tests.loc["Roman Urdu: verified_reflexion minus reflexion", "difference"] == pytest.approx(-0.2)
    assert tests.loc["gap in single minus gap in verified", ["difference", "first higher", "second higher"]].tolist() == pytest.approx([0.4, 4, 0])
    assert (tests["p_holm"] >= tests["p"]).all() and tests["p_holm"].min() == pytest.approx(min(1.0, 0.125 * 12))
