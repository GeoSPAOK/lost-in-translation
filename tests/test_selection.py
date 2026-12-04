"""Tests for the question selection of spec 01."""

import pandas as pd
import pytest

from text2sql.config import BENCHMARK_DIR, LEVELS, PILOT_PER_LEVEL, TEST_PER_LEVEL
from text2sql.selection import benchmark_tables, select_questions


def make_pool(per_level=12):
    """Small fake pool where questions come in pairs that share one gold query."""
    rows = []
    for level in LEVELS:
        for number in range(per_level):
            sql = f"SELECT {level}_{number // 2} FROM t"
            rows.append(
                {
                    "dev_index": len(rows),
                    "db_id": "shop",
                    "difficulty": level,
                    "question": f"{level} question {number}",
                    "gold_sql": sql if number % 2 else sql.upper() + " ;",
                    "gold_rows": 1,
                    "gold_error": "",
                }
            )
    pool = pd.DataFrame(rows)
    pool.loc[0, "gold_error"] = "no such table: t"
    return pool


def query_keys(table):
    """Database plus gold SQL with case, spacing and the final semicolon removed."""
    return table["db_id"] + "|" + table["gold_sql"].str.lower().str.split().str.join(" ").str.rstrip("; ")


def test_selection_fills_every_level_without_duplicates():
    selected = select_questions(make_pool(), seed=1, test_per_level=3, pilot_per_level=2)
    counts = selected.groupby(["difficulty", "role"]).size()
    for level in LEVELS:
        assert counts[level, "test"] == 3 and counts[level, "pilot"] == 2

    chosen = selected[selected["role"].isin(["test", "pilot"])]
    assert query_keys(chosen).is_unique
    assert (chosen["gold_error"] == "").all()
    assert selected.loc[0, "role"] == "ineligible"


def test_selection_is_fixed_by_the_seed():
    first = select_questions(make_pool(), seed=1, test_per_level=3, pilot_per_level=2)
    again = select_questions(make_pool(), seed=1, test_per_level=3, pilot_per_level=2)
    other = select_questions(make_pool(), seed=2, test_per_level=3, pilot_per_level=2)
    pd.testing.assert_frame_equal(first, again)
    assert list(first["draw_order"]) != list(other["draw_order"])

    test_rows = first[first["role"] == "test"].sort_values("qid")
    assert list(test_rows["qid"]) == [f"T{number:03d}" for number in range(1, 13)]
    assert not test_rows["draw_order"].is_monotonic_increasing


def test_selection_fails_when_a_level_is_too_small():
    with pytest.raises(ValueError, match="Not enough eligible questions"):
        select_questions(make_pool(), test_per_level=6, pilot_per_level=1)


def test_benchmark_files_follow_the_spec():
    test = pd.read_csv(BENCHMARK_DIR / "test_en.csv")
    pilot = pd.read_csv(BENCHMARK_DIR / "pilot_en.csv")
    assert test["difficulty"].value_counts().to_dict() == dict.fromkeys(LEVELS, TEST_PER_LEVEL)
    assert pilot["difficulty"].value_counts().to_dict() == dict.fromkeys(LEVELS, PILOT_PER_LEVEL)
    assert list(test["qid"]) == [f"T{number:03d}" for number in range(1, 201)]
    assert list(pilot["qid"]) == [f"P{number:02d}" for number in range(1, 21)]

    both = pd.concat([test, pilot])
    assert both["dev_index"].is_unique and query_keys(both).is_unique
    assert both["gold_rows"].notna().all()

    # Run order must not follow difficulty, or memory size would grow with it
    levels_per_block = pd.crosstab(test.index // 50, test["difficulty"])
    assert levels_per_block.shape == (4, 4) and (levels_per_block >= 5).all().all()


def test_rerun_reproduces_the_committed_files(real_selection):
    for name, table in benchmark_tables(real_selection).items():
        saved = (BENCHMARK_DIR / name).read_text(encoding="utf-8")
        assert table.to_csv(index=False, lineterminator="\n") == saved
