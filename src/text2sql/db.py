"""Read-only access to the SQLite databases."""

import sqlite3
from contextlib import closing
from pathlib import Path


def run_query(db_path, sql):
    """Run one SQL statement on a read-only connection and return (rows, error)."""
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            # Some Spider databases hold bytes that are not valid UTF-8
            connection.text_factory = lambda raw: raw.decode(errors="ignore")
            return connection.execute(sql).fetchall(), None
    except sqlite3.Error as error:
        return None, str(error)
