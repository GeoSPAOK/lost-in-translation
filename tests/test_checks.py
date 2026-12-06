"""Spec 11: the checks of Python and the two checked modes. A scripted client stands in for the model."""

import json
import sqlite3
from contextlib import closing

import pandas as pd
import pytest
from test_agent import ScriptedClient, said

from text2sql.agent import CHECK_NOTES, CHECKED_LESSON_REQUEST, CHECKS_ID, FEEDBACK, NO_CALL, PROMPT_ID, STORED_AS_WRITTEN, VERIFIER_ID, answer, read_runs, run_benchmark
from text2sql.checks import NOT_USED, ONLY_NULL, check_statement
from text2sql.config import CHECKED_MODES, LANGUAGES, MODES
from text2sql.db import run_query
from text2sql.evaluation import CHECKED_TESTS, comparisons, score_runs
from text2sql.spider import database_path

STUDENTS = [("Ayesha", "F", "Lahore", 21), ("Bilal", "M", "Karachi ", 23), ("Chand", "M", "Lahore", 19), ("Dua", "F", "Multan", 22), ("Erum", "F", "Lahore", 20)]
STUDENTS += [("Faiz", "M", "Quetta", 25), ("Gul", "F", "Lahore", 24), ("Hina", "F", "Multan", 21), ("Imran", "M", "Lahore", 22)]
CLEAN = "SELECT name FROM students WHERE sex = 'F'"
# Runs and returns rows, but one of its two texts is not in the data
ROWS = "SELECT name FROM students WHERE city = 'Lahore' OR sex = 'female'"
NO_ROWS = "SELECT name FROM students WHERE city = 'Lahore' AND sex = 'female'"
SEX = "'female' is not a value of students.sex. The column holds only: 'F', 'M'."


@pytest.fixture
def world(tmp_path):
    """A small school database and a two question benchmark in both languages."""
    path = database_path("school", tmp_path / "raw")
    path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE students (name TEXT, sex TEXT, city TEXT, age INTEGER)")
        connection.execute("CREATE TABLE clubs (name TEXT, city TEXT)")
        connection.executemany("INSERT INTO students VALUES (?, ?, ?, ?)", STUDENTS)
        connection.executemany("INSERT INTO clubs VALUES (?, ?)", [("Chess", "Lahore"), ("Drama", "Multan")])
        connection.commit()
    (tmp_path / "benchmark").mkdir()
    for language in LANGUAGES:
        rows = [{"qid": qid, "db_id": "school", "difficulty": "easy", "question": f"{language} wording of {qid}", "gold_sql": "SELECT 'GOLD ANSWER'"} for qid in ("M1", "M2")]
        pd.DataFrame(rows).to_csv(tmp_path / "benchmark" / f"mini_{language}.csv", index=False)
    return tmp_path


@pytest.fixture
def school(world):
    return database_path("school", world / "raw")


def found(school, sql, question="List the students", known=()):
    return check_statement(school, question, sql, run_query(school, sql), known)


def test_the_sql_tool_names_the_columns_a_statement_reads(school):
    assert run_query(school, "SELECT s.name FROM students AS s WHERE s.sex = 'F'")["reads"] == [("students", "name"), ("students", "sex")]
    assert run_query(school, "SELECT colour FROM students")["reads"] == []


def test_a_stored_text_passes_and_a_text_that_is_not_stored_gets_a_hint(school):
    assert found(school, CLEAN) == {"problems": [], "stored": ["'F' in students.sex"]}
    assert found(school, "SELECT name FROM students WHERE sex = 'female'")["problems"] == [SEX]
    hints = {
        "city = 'lahore'": "'lahore' is not a value of students.city. It is stored there in another case or with other spaces: 'Lahore'.",
        "city = 'Karachi'": "'Karachi' is not a value of students.city. It is stored there in another case or with other spaces: 'Karachi '.",
        "name = 'Ayesh'": "'Ayesh' is not a value of students.name. Values there that contain it: 'Ayesha'.",
        # The column has more than 8 names, so they are not listed
        "name = 'Zed'": "'Zed' is not a value of students.name. No value there contains it.",
        "name <> 'O''Neil'": "'O''Neil' is not a value of students.name. No value there contains it.",
    }
    for condition, line in hints.items():
        assert found(school, f"SELECT name FROM students WHERE {condition}")["problems"] == [line]


def test_the_check_follows_aliases_joins_lists_and_patterns_and_is_silent_when_unsure(school):
    joined = "SELECT s.name FROM students AS s JOIN clubs AS c ON s.city = c.city WHERE c.name IN ('Chess', 'Golf') AND s.sex != 'M'"
    # Both tables have a column called name: Chess is in one of them, Golf in neither
    assert found(school, joined) == {
        "problems": ["'Golf' is not a value of clubs.name. The column holds only: 'Chess', 'Drama'.", "'Golf' is not a value of students.name. No value there contains it."],
        "stored": ["'Chess' in clubs.name", "'M' in students.sex"],
    }
    assert found(school, "SELECT name FROM students WHERE city LIKE 'lah%'") == {"problems": [], "stored": ["'lah%' in students.city"]}
    assert found(school, "SELECT name FROM students WHERE name NOT LIKE '%xyz%'")["problems"] == ["No value of students.name matches the pattern '%xyz%'. No value there contains it."]

    # A function call, a name that is no column and a text on the left side are left alone
    for silent in ("WHERE lower(sex) = 'female'", "GROUP BY name HAVING max(sex) = 'female'", "WHERE 'female' = sex", "WHERE sex = ''"):
        assert found(school, f"SELECT name FROM students {silent}") == {"problems": [], "stored": []}
    labelled = "SELECT name, CASE WHEN age > 21 THEN 'old' ELSE 'young' END AS kind FROM students GROUP BY name HAVING kind = 'ancient'"
    assert found(school, labelled) == {"problems": [], "stored": []}


def test_a_result_of_null_and_a_value_the_statement_lacks_are_reported(school):
    assert found(school, "SELECT max(age), min(age) FROM students WHERE age > 100")["problems"] == [ONLY_NULL]
    assert found(school, "SELECT count(*) FROM students WHERE age > 100")["problems"] == []

    question = "Show the 3 oldest students from 'Lahore ' who are older than 21 and not in \"Chess\""
    lacking = found(school, "SELECT name FROM students ORDER BY age DESC LIMIT 3", question)["problems"]
    assert lacking == [NOT_USED.format(value="'Lahore '"), NOT_USED.format(value="21"), NOT_USED.format(value='"Chess"')]
    # Case and spaces at the ends do not count, and neither does a number of one digit
    full = "SELECT s.name FROM students s WHERE s.city = 'LAHORE' AND s.age > 21 AND s.name NOT IN (SELECT 'chess') ORDER BY s.age DESC"
    assert not [line for line in found(school, full, question)["problems"] if line.startswith("The question")]
    # A finding the model has already seen is not sent again
    assert found(school, "SELECT name FROM students LIMIT 3", question, known=lacking)["problems"] == []


def test_a_clean_statement_ends_a_checked_run_with_the_request_of_correction(school):
    client, other = ScriptedClient([said(CLEAN)]), ScriptedClient([said(CLEAN)])
    outcome = answer(client, "List the female students", school, "checked")
    answer(other, "List the female students", school, "correction")
    assert len(client.requests) == 1 and client.requests == other.requests
    assert (outcome["status"], outcome["attempts"][0]["checks"]) == ("ok", {"problems": [], "stored": ["'F' in students.sex"]})


def test_a_finding_goes_back_as_facts_and_the_model_corrects_or_confirms(school):
    client = ScriptedClient([said(ROWS), said(CLEAN)])
    outcome = answer(client, "List the female students", school, "checked")
    assert [attempt["status"] for attempt in outcome["attempts"]] == ["ok", "ok"] and outcome["sql"] == CLEAN
    tool_result, note = client.requests[1]["messages"][2]["content"]
    assert (tool_result["is_error"], note["text"]) == (False, CHECK_NOTES["ok"].format(facts=f"- {SEX}"))
    assert tool_result["content"].startswith("Rows: 5") and "<checks>\n- 'female' is not a value" in note["text"]
    # The corrected statement is checked too, and it is clean
    assert [attempt["checks"]["problems"] for attempt in outcome["attempts"]] == [[SEX], []]

    kept = answer(ScriptedClient([said(ROWS), said(f"  {ROWS} ;")]), "List the students", school, "checked")
    assert len(kept["attempts"]) == 2 and kept["attempts"][1]["checks"] is None and kept["status"] == "ok"

    # A changed statement with the same finding is accepted: a fact is sent once per run
    again = ScriptedClient([said(ROWS), said(ROWS + " ORDER BY name")])
    once = answer(again, "List the students", school, "checked")
    assert len(once["attempts"]) == 2 and once["attempts"][1]["checks"]["problems"] == [] and again.replies == []


def test_an_empty_result_gets_the_findings_and_the_stored_texts(school):
    client = ScriptedClient([said(NO_ROWS), said(CLEAN)])
    fixed = answer(client, "List the female students of Lahore", school, "checked")
    facts = f"- {SEX}\n- " + STORED_AS_WRITTEN.format(texts="'Lahore' in students.city")
    assert client.requests[1]["messages"][2]["content"][1]["text"] == CHECK_NOTES["empty"].format(facts=facts)
    assert [attempt["status"] for attempt in fixed["attempts"]] == ["empty", "ok"]

    # With every text stored the note says so, and the same statement again confirms the empty result
    stored = "SELECT name FROM students WHERE city = 'Quetta' AND sex = 'F'"
    client = ScriptedClient([said(stored), said(stored)])
    confirmed = answer(client, "List the female students of Quetta", school, "checked")
    expected = CHECK_NOTES["empty"].format(facts="- " + STORED_AS_WRITTEN.format(texts="'Quetta' in students.city, 'F' in students.sex"))
    assert client.requests[1]["messages"][2]["content"][1]["text"] == expected and confirmed["status"] == "empty"

    # Without a text to look up, the note is the one of spec 04
    plain = "SELECT name FROM students WHERE age > 99"
    client = ScriptedClient([said(plain), said(plain)])
    answer(client, "List the old students", school, "checked")
    assert client.requests[1]["messages"][2]["content"][1]["text"] == FEEDBACK["empty"]


def test_failed_and_last_statements_are_not_checked(school):
    client = ScriptedClient([said("SELECT colour FROM students"), said(ROWS), said("SELECT name FROM students WHERE sex = 'woman' OR age > 0")])
    outcome = answer(client, "List the students", school, "checked")
    assert [attempt["status"] for attempt in outcome["attempts"]] == ["error", "ok", "ok"]
    checks = [attempt["checks"] for attempt in outcome["attempts"]]
    assert checks[0] is None and checks[1]["problems"] == [SEX] and checks[2] is None
    assert len(client.requests) == CHECKED_MODES["checked"] == MODES["correction"] == 3


def test_checked_reflexion_writes_a_lesson_after_a_finding(school):
    client = ScriptedClient([said(ROWS), said(CLEAN), said(text="Lesson: Sex is stored as F and M.")])
    outcome = answer(client, "List the female students", school, "checked_reflexion", ["Ages are whole years."])
    assert outcome["lesson"]["text"] == "Sex is stored as F and M." and outcome["lessons_used"] == ["Ages are whole years."]
    asked = client.requests[2]
    assert asked["tool_choice"] == NO_CALL and asked["messages"][-1]["content"][-1]["text"] == CHECKED_LESSON_REQUEST

    clean = ScriptedClient([said(CLEAN)])
    assert answer(clean, "List the female students", school, "checked_reflexion")["lesson"] is None and len(clean.requests) == 1
    # The mode without memory writes no lesson, whatever happens
    assert answer(ScriptedClient([said(ROWS), said(CLEAN)]), "List the female students", school, "checked")["lesson"] is None


def test_checked_run_log_has_its_own_modes_and_stamp_and_never_reads_the_gold(world):
    folders = {"benchmark_dir": world / "benchmark", "runs_dir": world / "runs", "raw_dir": world / "raw"}
    client = ScriptedClient(lambda request: said(text="A lesson.") if request["tool_choice"] == NO_CALL else said(ROWS if len(request["messages"]) == 1 else CLEAN))
    run_benchmark("mini", client=client, workers=1, checks=True, **folders)
    records = read_runs("mini_checked", world / "runs")
    assert [(record["qid"], record["language"], record["mode"]) for record in records] == [(qid, language, mode) for qid in ("M1", "M2") for language in LANGUAGES for mode in CHECKED_MODES]
    assert {record["prompt"] for record in records} == {f"{PROMPT_ID}+{CHECKS_ID}"}
    assert "GOLD ANSWER" not in json.dumps(client.requests, default=str) and "GOLD ANSWER" not in json.dumps(records)
    # The second question of a language reads the lesson its first question wrote, in the memory mode only
    assert [len(record["lessons_used"]) for record in records if record["language"] == "ur"] == [0, 0, 0, 1]

    scores = score_runs("mini", "mini_checked", **folders)
    assert scores[["checks", "first_check", "kept"]].drop_duplicates().to_dict("records") == [{"checks": 1, "first_check": "finding", "kept": False}]
    assert scores["attempts"].eq(2).all() and not scores["correct"].any()

    # Every experiment keeps a log of its own
    for options in ({"name": "mini_checked"}, {"name": "mini_checked", "verifier": True}, {"checks": True, "verifier": True}):
        with pytest.raises(SystemExit):
            run_benchmark("mini", client=client, workers=1, **options, **folders)
    assert len(read_runs("mini_checked", world / "runs")) == len(records)


def test_the_checks_are_pinned_and_the_older_fingerprints_did_not_move():
    assert (PROMPT_ID, VERIFIER_ID, CHECKS_ID) == ("d23d9e11970b", "09f096fa063b", "07a31a40de7e")
    # The new modes are kept out of MODES, which is part of the first fingerprint
    assert not set(CHECKED_MODES) & set(MODES) and list(CHECKED_MODES) == ["checked", "checked_reflexion"]


def test_the_planned_tests_of_spec_11_are_twelve():
    modes = [*MODES, *CHECKED_MODES]
    rows = [{"qid": f"T{number}", "language": language, "mode": mode, "correct": (number + len(mode)) % 3 > 0} for number in range(12) for language in LANGUAGES for mode in modes]
    table = comparisons(pd.DataFrame(rows), **CHECKED_TESTS)
    assert table["kind"].value_counts().to_dict() == {"mode gain": 8, "language gap": 2, "gap change": 2}
    assert len(comparisons(pd.DataFrame(rows)[lambda frame: frame["mode"].isin(MODES)])) == 11
