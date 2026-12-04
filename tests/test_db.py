"""Tests for the guarded SQL tool of spec 03."""

import sqlite3
from contextlib import closing

import pandas as pd
import pytest

from text2sql.config import BENCHMARK_DIR, MAX_ROWS, RAW_DIR
from text2sql.db import result_text, run_query, schema_text
from text2sql.spider import database_path

NUMBERS = "WITH RECURSIVE numbers(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM numbers{limit}) "
ENDLESS = NUMBERS.format(limit="") + "SELECT COUNT(*) FROM numbers"
MANY_ROWS = NUMBERS.format(limit=" LIMIT 5000") + "SELECT n FROM numbers"


@pytest.fixture
def shop(tmp_path):
    """Small shop database with one missing value and one very long value."""
    path = tmp_path / "shop.sqlite"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, price REAL)")
        connection.execute("CREATE TABLE orders (\n\n  item_id INTEGER REFERENCES items(id),\n  qty INTEGER\n)")
        connection.executemany("INSERT INTO items (name, price) VALUES (?, ?)", [("shirt", 1200.0), ("x" * 200, 5.5), ("cap", None)])
        connection.commit()
    return path


def test_reads_return_rows_and_empty_results_are_flagged(shop):
    result = run_query(shop, "SELECT name, price FROM items WHERE price > 1000")
    assert (result["status"], result["columns"], result["rows"]) == ("ok", ["name", "price"], [("shirt", 1200.0)])
    assert result["error"] == "" and not result["truncated"] and result["seconds"] >= 0
    assert run_query(shop, "SELECT name FROM items WHERE price > 9999")["status"] == "empty"
    assert run_query(shop, "SELECT name FROM items; -- trailing note")["status"] == "ok"
    assert run_query(shop, "WITH cheap AS (SELECT name FROM items WHERE price < 10) SELECT COUNT(*) FROM cheap")["rows"] == [(1,)]


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO items (name) VALUES ('hat')",
        "UPDATE items SET price = 0",
        "DELETE FROM items",
        "DROP TABLE items",
        "CREATE TABLE notes (text TEXT)",
        "CREATE TEMP TABLE notes (text TEXT)",
        "ALTER TABLE items ADD COLUMN colour TEXT",
        "ATTACH DATABASE 'other.sqlite' AS other",
        "PRAGMA writable_schema = 1",
        "PRAGMA table_info(items)",
        "VACUUM",
        "BEGIN",
    ],
)
def test_writes_and_admin_statements_are_blocked(shop, statement):
    before = shop.read_bytes()
    result = run_query(shop, statement)
    assert result["status"] == "blocked" and result["rows"] == []
    assert shop.read_bytes() == before


def test_bad_statements_come_back_as_errors(shop, tmp_path):
    assert "no such column" in run_query(shop, "SELECT missing FROM items")["error"]

    two = run_query(shop, "SELECT 1; DROP TABLE items")
    assert two["status"] == "error" and "one statement" in two["error"]
    assert run_query(shop, "SELECT COUNT(*) FROM items")["rows"] == [(3,)]

    for nothing in ("", "   ", "-- only a comment"):
        assert run_query(shop, nothing)["status"] == "error"
    assert run_query(shop, "SELECT load_extension('x')")["status"] in ("error", "blocked")
    assert "too big" in run_query(shop, "SELECT zeroblob(500000000)")["error"]
    assert "unable to open" in run_query(tmp_path / "missing.sqlite", "SELECT 1")["error"]


def test_limits_stop_endless_and_oversized_queries(shop):
    endless = run_query(shop, ENDLESS, timeout=0.2)
    assert endless["status"] == "timeout" and "0.2 seconds" in endless["error"] and endless["seconds"] < 5

    cut = run_query(shop, MANY_ROWS, max_rows=100)
    assert cut["status"] == "ok" and cut["truncated"] and len(cut["rows"]) == 100
    full = run_query(shop, MANY_ROWS, max_rows=None)
    assert len(full["rows"]) == 5000 and not full["truncated"]


def test_result_text_is_short_and_plain(shop):
    lines = result_text(run_query(shop, "SELECT name, price FROM items ORDER BY id"), shown=2).splitlines()
    assert lines == ["Rows: 3 (first 2 shown)", "name | price", "shirt | 1200.0", "x" * 77 + "... | 5.5"]
    assert result_text(run_query(shop, "SELECT name, price FROM items WHERE name = 'cap'")) == "Rows: 1\nname | price\ncap | NULL"
    assert result_text(run_query(shop, "SELECT name FROM items WHERE price < 0")) == "Rows: 0"
    assert result_text(run_query(shop, "DELETE FROM items")) == "Blocked: Only read-only SELECT statements are allowed."
    assert result_text(run_query(shop, MANY_ROWS, max_rows=100)).startswith("Rows: more than 100 (first 5 shown)")


def test_schema_text_lists_every_table(shop, tmp_path):
    tables = schema_text(shop).split("\n\n")
    assert len(tables) == 2 and all(table.startswith("CREATE TABLE") for table in tables)
    assert tables[1].endswith("(\nitem_id INTEGER REFERENCES items(id),\nqty INTEGER\n)")
    assert "sqlite_sequence" not in schema_text(shop)

    empty = tmp_path / "empty.sqlite"
    sqlite3.connect(empty).close()
    with pytest.raises(ValueError, match="no tables"):
        schema_text(empty)


def test_benchmark_gold_queries_fit_the_default_limits():
    if not (RAW_DIR / "dev.json").exists():
        pytest.skip("Spider raw data is missing, run: python -m text2sql.selection")
    questions = pd.concat([pd.read_csv(BENCHMARK_DIR / f"{split}_en.csv") for split in ("test", "pilot")])
    assert questions["gold_rows"].max() < MAX_ROWS
    for row in questions.itertuples():
        result = run_query(database_path(row.db_id), row.gold_sql)
        assert result["status"] in ("ok", "empty") and not result["truncated"], row.qid
        assert len(result["rows"]) == row.gold_rows, row.qid
