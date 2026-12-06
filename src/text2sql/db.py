"""Spec 03: the guarded read-only SQL tool shared by the agent, the evaluation and the demo."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from text2sql.config import MAX_ROWS, MAX_VALUE_BYTES, QUERY_TIMEOUT_S, SHOWN_CELL_CHARS, SHOWN_ROWS

# A query may only select, read columns, call functions and use WITH. Everything else is denied
ALLOWED_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
# Statuses of a statement that ran, with rows or without
RAN = ("ok", "empty")


def run_query(db_path, sql, timeout=QUERY_TIMEOUT_S, max_rows=MAX_ROWS):
    """Run one SQL statement under the guards. Returns status, columns, rows, truncated, error, reads and seconds."""
    started = time.perf_counter()
    stopped, reads = {}, set()

    def authorize(action, table, column, *_details):
        if action in ALLOWED_ACTIONS:
            # Spec 11: SQLite names each column a statement reads, which a check can then look up
            if action == sqlite3.SQLITE_READ:
                reads.add((table, column))
            return sqlite3.SQLITE_OK
        stopped["blocked"] = "Only read-only SELECT statements are allowed."
        return sqlite3.SQLITE_DENY

    def out_of_time():
        if timeout is not None and time.perf_counter() - started > timeout:
            stopped["timeout"] = f"The query was stopped after {timeout:g} seconds."
        return "timeout" in stopped

    result = {"status": "error", "columns": [], "rows": [], "truncated": False, "error": "", "reads": []}
    try:
        with closing(sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            # Some Spider databases hold bytes that are not valid UTF-8
            connection.text_factory = lambda raw: raw.decode(errors="ignore")
            connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE_BYTES)
            connection.set_authorizer(authorize)
            connection.set_progress_handler(out_of_time, 10_000)
            cursor = connection.execute(sql)
            if cursor.description is None:
                raise sqlite3.Error("The text holds no SQL statement.")
            rows = cursor.fetchall() if max_rows is None else cursor.fetchmany(max_rows + 1)
            result.update(status="ok" if rows else "empty", columns=[column[0] for column in cursor.description])
            result.update(rows=rows[:max_rows], truncated=len(rows) > len(rows[:max_rows]), reads=sorted(reads))
    except sqlite3.Error as error:
        # A guard that fired explains the failure better than the raw SQLite message
        result["status"], result["error"] = next(iter(stopped.items()), ("error", str(error)))
    result["seconds"] = round(time.perf_counter() - started, 4)
    return result


def result_text(result, shown=SHOWN_ROWS):
    """Describe a query result in a few plain lines, as the model or a user reads it."""
    if result["error"]:
        return f"{result['status'].capitalize()}: {result['error']}"

    def cell(value):
        text = "NULL" if value is None else str(value).replace("\n", " ")
        return text if len(text) <= SHOWN_CELL_CHARS else text[: SHOWN_CELL_CHARS - 3] + "..."

    rows = result["rows"]
    total = f"more than {len(rows)}" if result["truncated"] else str(len(rows))
    lines = [f"Rows: {total}" + (f" (first {shown} shown)" if len(rows) > shown else "")]
    if rows:
        lines += [" | ".join(cell(value) for value in row) for row in (result["columns"], *rows[:shown])]
    return "\n".join(lines)


def schema_text(db_path):
    """Return the CREATE TABLE statements of a database as one text, in creation order."""
    tables = run_query(db_path, "SELECT sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid")
    if tables["status"] != "ok":
        raise ValueError(f"No schema could be read from {db_path}: {tables['error'] or 'the database has no tables'}")
    return "\n\n".join("\n".join(line.strip() for line in sql.splitlines() if line.strip()) for (sql,) in tables["rows"])
