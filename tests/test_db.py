"""Tests for the read-only SQLite runner."""

import sqlite3
from contextlib import closing

from text2sql.db import run_query


def test_run_query_reads_but_never_writes(tmp_path):
    db_path = tmp_path / "shop.sqlite"
    with closing(sqlite3.connect(db_path)) as connection:
        connection.execute("CREATE TABLE items (name TEXT)")
        connection.execute("INSERT INTO items VALUES ('shirt')")
        connection.commit()

    assert run_query(db_path, "SELECT name FROM items") == ([("shirt",)], None)

    rows, error = run_query(db_path, "SELECT missing FROM items")
    assert rows is None and "no such column" in error

    rows, error = run_query(db_path, "DELETE FROM items")
    assert rows is None and "readonly" in error
    assert run_query(db_path, "SELECT COUNT(*) FROM items") == ([(1,)], None)

    rows, error = run_query(tmp_path / "missing.sqlite", "SELECT 1")
    assert rows is None and "unable to open" in error
