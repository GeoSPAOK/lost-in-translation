"""Spec 11: facts that Python reads from a statement, its result and the database. No model and no gold SQL."""

import re

from text2sql.config import SHOWN_CELL_CHARS
from text2sql.db import RAN, run_query
from text2sql.translation import PROTECTED

# A column, a comparison and the quoted text behind it. After IN the texts form a list
COMPARISON = re.compile(r"""([A-Za-z_]\w*)[\]"`]?\s*(==?|!=|<>|(?:NOT\s+)?LIKE\b|(?:NOT\s+)?IN\s*\()\s*((?:'(?:[^']|'')*'[\s,]*)+)""", re.IGNORECASE)
QUOTED = re.compile(r"'((?:[^']|'')*)'")
# Texts looked up per statement, and stored values shown per finding
MAX_TEXTS, MAX_VALUES = 10, 8
# A lookup is one read-only statement, sent through the guarded SQL tool like every other
LOOKUP = "SELECT DISTINCT {field} FROM {source} WHERE {condition} ORDER BY 1 LIMIT {limit}"
# Where to look when a column does not hold a text as written, tried in this order
LOOKS = {"near": "lower(trim({field})) = lower({core})", "inside": "instr(lower({field}), lower({core})) > 0", "all": "typeof({field}) = 'text'"}
NOT_STORED = "{text} is not a value of {column}. {hint}"
NO_MATCH = "No value of {column} matches the pattern {text}. {hint}"
# What each of these lookups says when it finds something
HINTS = {
    "near": "It is stored there in another case or with other spaces: {values}.",
    "inside": "Values there that contain it: {values}.",
    "all": "The column holds only: {values}.",
    "none": "No value there contains it.",
}
ONLY_NULL = "The result is one row that holds only NULL. An aggregate such as max, min, avg or sum returns NULL when no row matches the conditions."
NOT_USED = "The question holds the value {value}. The statement does not contain it."
# Everything that shapes the text of a finding, for the fingerprint of the checks
SHAPE = [COMPARISON.pattern, QUOTED.pattern, PROTECTED.pattern, MAX_TEXTS, MAX_VALUES, LOOKUP, LOOKS, NOT_STORED, NO_MATCH, HINTS, ONLY_NULL, NOT_USED]


def quoted(value, mark="'"):
    """A value the way SQL writes it: between quotes, with every quote inside doubled."""
    return mark + str(value).replace(mark, mark * 2) + mark


def how_stored(db_path, table, column, text, pattern=False):
    """Empty when the column holds the text. Otherwise a hint on what it holds instead, or None when the lookup failed."""
    field, source = quoted(column, '"'), quoted(table, '"')

    def values(condition):
        found = run_query(db_path, LOOKUP.format(field=field, source=source, condition=condition, limit=MAX_VALUES + 1))
        return [str(row[0])[:SHOWN_CELL_CHARS] for row in found["rows"]] if found["status"] in RAN else None

    exact = values(f"{field} {'LIKE' if pattern else '='} {quoted(text)}")
    if exact is None or exact:
        return None if exact is None else ""
    # The text without the wildcards of a pattern and without spaces at its ends
    core = quoted((text.strip("%") if pattern else text).strip())
    for kind, look in LOOKS.items():
        found = values(look.format(field=field, core=core)) or []
        # All values of a column are a hint only when they are few
        if found and (kind != "all" or len(found) <= MAX_VALUES):
            return HINTS[kind].format(values=", ".join(map(quoted, found[:MAX_VALUES])) + (" and more" if len(found) > MAX_VALUES else ""))
    return HINTS["none"]


def check_statement(db_path, question, sql, result, known=()):
    """Check one statement that ran. Returns the findings not sent before and the texts that are stored as written."""
    problems, stored, places = [], [], {}
    # SQLite names every column the statement reads, so an alias or a join cannot mislead the lookup
    for table, column in result["reads"]:
        places.setdefault(column.lower(), []).append((table, column))
    compared = [(match[1].lower(), match[2].upper().endswith("LIKE"), text.replace("''", "'")) for match in COMPARISON.finditer(sql) for text in QUOTED.findall(match[3])]
    for name, pattern, text in list(dict.fromkeys(compared))[:MAX_TEXTS]:
        looked = [(table, column, how_stored(db_path, table, column, text, pattern)) for table, column in places.get(name, []) if text.strip("% ")]
        looked = [look for look in looked if look[2] is not None]
        if not looked:
            continue
        # Two tables may share the column name. The text counts as stored when one of them holds it
        held = [look for look in looked if not look[2]]
        for table, column, hint in held[:1] or looked:
            if hint:
                problems.append((NO_MATCH if pattern else NOT_STORED).format(text=quoted(text), column=f"{table}.{column}", hint=hint))
            else:
                stored.append(f"{quoted(text)} in {table}.{column}")

    rows = result["rows"]
    if len(rows) == 1 and all(value is None for value in rows[0]):
        problems.append(ONLY_NULL)

    statement = sql.lower().replace("''", "'")
    for value in dict.fromkeys(PROTECTED.findall(question)):
        bare = value.strip("\"'").strip()
        # A number of one digit is skipped: "top 3" or "at least 2" can be written in other ways
        if (value[0] in "\"'" or len(bare) > 1) and bare.lower() not in statement:
            problems.append(NOT_USED.format(value=value))
    return {"problems": [line for line in problems if line not in known], "stored": stored}
