"""Tests for the agent of spec 04. A scripted client stands in for the Claude API, so no test costs money."""

import sqlite3
from contextlib import closing

import pandas as pd
import pytest
from anthropic.types import Message

from text2sql import agent
from text2sql.agent import FEEDBACK, LESSON_REQUEST, NO_CALL, ONE_CALL, PROMPT_ID, REQUEST, RETRY, answer, question_prompt, read_runs, run_benchmark, run_cost
from text2sql.config import LANGUAGES, MODEL, MODES
from text2sql.spider import database_path

GOOD = "SELECT name FROM items"
BAD = "SELECT colour FROM items"
EMPTY = "SELECT name FROM items WHERE price > 9999"
QUESTIONS = [
    ("M1", "shop", "List the broken item names", "Broken items ke naam batao"),
    ("M2", "shop", "How many items are there?", "Kitne items hain?"),
    ("M3", "club", "List the member names", "Members ke naam batao"),
]


def said(sql=None, text=None, stop=None):
    """One scripted model response: a tool call with SQL, plain text, or a response that was cut."""
    content = [{"type": "thinking", "thinking": "", "signature": "sig"}]
    if sql is not None:
        content.append({"type": "tool_use", "id": "toolu_1", "name": "run_sql", "input": {"sql": sql}})
    if text is not None:
        content.append({"type": "text", "text": text})
    stop = stop or ("tool_use" if sql is not None else "end_turn")
    usage = {"input_tokens": 1000, "output_tokens": 500}
    return Message.model_validate({"id": "msg_1", "type": "message", "role": "assistant", "model": MODEL, "content": content, "stop_reason": stop, "stop_sequence": None, "usage": usage})


class ScriptedClient:
    """Stands in for the Claude client. Replies come from a list or a function, and every request is kept."""

    def __init__(self, replies):
        self.replies, self.requests, self.messages = replies, [], self

    def create(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        return self.replies(request) if callable(self.replies) else self.replies.pop(0)


def scripted_model(request):
    """Fails the first attempt of a 'broken' question, answers the rest, and writes a lesson when asked."""
    first, last = request["messages"][0]["content"], request["messages"][-1]["content"]
    question = first.split("<question>\n")[1].split("\n</question>")[0]
    if isinstance(last, list) and last[-1]["text"] == LESSON_REQUEST:
        return said(text=f"Lesson from: {question}")
    if "roken" in question and len(request["messages"]) == 1:
        return said(BAD)
    return said("SELECT name FROM members" if "members" in first else GOOD)


@pytest.fixture
def world(tmp_path):
    """Two small databases and a three question benchmark in both languages."""
    for db, table in (("shop", "items"), ("club", "members")):
        path = database_path(db, tmp_path / "raw")
        path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(path)) as connection:
            connection.execute(f"CREATE TABLE {table} (name TEXT, price REAL)")
            connection.executemany(f"INSERT INTO {table} VALUES (?, ?)", [("shirt", 1200.0), ("cap", 300.0)])
            connection.commit()
    (tmp_path / "benchmark").mkdir()
    for column, language in enumerate(LANGUAGES, start=2):
        rows = [{"qid": q[0], "db_id": q[1], "difficulty": "easy", "question": q[column], "gold_sql": "SELECT 'GOLD ANSWER'"} for q in QUESTIONS]
        pd.DataFrame(rows).to_csv(tmp_path / "benchmark" / f"mini_{language}.csv", index=False)
    return tmp_path


@pytest.fixture
def shop(world):
    return database_path("shop", world / "raw")


def run_mini(world, client, name="mini", **options):
    """Run the mini benchmark one request at a time and return its records."""
    run_benchmark("mini", name=name, client=client, workers=1, benchmark_dir=world / "benchmark", runs_dir=world / "runs", raw_dir=world / "raw", **options)
    return read_runs(name, world / "runs")


def test_question_prompt_holds_schema_question_and_lessons():
    plain = question_prompt("CREATE TABLE items (name TEXT)", "Kitne items hain?")
    assert plain == "<schema>\nCREATE TABLE items (name TEXT)\n</schema>\n\n<question>\nKitne items hain?\n</question>"
    with_memory = question_prompt("S", "Q", ["Prices are in rupees.", "Names are lowercase."])
    assert "<lessons>\nLessons from earlier questions on this database:\n- Prices are in rupees.\n- Names are lowercase.\n</lessons>" in with_memory


def test_single_mode_never_retries(shop):
    client = ScriptedClient([said(BAD)])
    outcome = answer(client, "List the colours", shop, "single")
    assert [attempt["status"] for attempt in outcome["attempts"]] == ["error"] and len(client.requests) == 1
    assert (outcome["sql"], outcome["status"], outcome["lesson"], outcome["lessons_used"]) == (BAD, "error", None, [])
    assert "no such column" in outcome["attempts"][0]["error"]

    empty = answer(ScriptedClient([said(EMPTY)]), "List the costly items", shop, "single")
    assert empty["status"] == "empty" and len(empty["attempts"]) == 1


def test_correction_feeds_the_failure_back_until_rows_come(shop):
    client = ScriptedClient([said(BAD), said(GOOD)])
    outcome = answer(client, "List the names", shop, "correction")
    assert [attempt["status"] for attempt in outcome["attempts"]] == ["error", "ok"]
    assert (outcome["sql"], outcome["status"], outcome["lesson"]) == (GOOD, "ok", None)
    assert outcome["attempts"][1]["rows"] == 2 and outcome["attempts"][1]["response"]["stop_reason"] == "tool_use"

    history = client.requests[1]["messages"]
    assert [message["role"] for message in history] == ["user", "assistant", "user"]
    tool_result, note = history[2]["content"]
    assert (tool_result["tool_use_id"], tool_result["is_error"], note["text"]) == ("toolu_1", True, RETRY)
    assert tool_result["content"].startswith("Error: no such column")

    stubborn = ScriptedClient([said(BAD), said(BAD), said(BAD)])
    assert len(answer(stubborn, "List the names", shop, "correction")["attempts"]) == MODES["correction"] == 3
    assert stubborn.replies == []


def test_empty_result_can_be_confirmed_or_fixed(shop):
    client = ScriptedClient([said(EMPTY), said("  " + EMPTY + " ;")])
    confirmed = answer(client, "List the costly items", shop, "correction")
    assert [attempt["status"] for attempt in confirmed["attempts"]] == ["empty", "empty"] and len(client.requests) == 2
    tool_result, note = client.requests[1]["messages"][2]["content"]
    assert (tool_result["content"], tool_result["is_error"], note["text"]) == ("Rows: 0", False, FEEDBACK["empty"])

    fixed = answer(ScriptedClient([said(EMPTY), said(GOOD)]), "List the names", shop, "correction")
    assert [attempt["status"] for attempt in fixed["attempts"]] == ["empty", "ok"]

    # A different empty statement is a new try, not a confirmation
    other = EMPTY.replace("9999", "8888")
    changed = answer(ScriptedClient([said(EMPTY), said(other), said(GOOD)]), "List the names", shop, "correction")
    assert [attempt["status"] for attempt in changed["attempts"]] == ["empty", "empty", "ok"]


def test_missing_and_cut_tool_calls_are_never_run(shop):
    client = ScriptedClient([said(text="Which table do you mean?"), said(GOOD)])
    nudged = answer(client, "List the names", shop, "correction")
    assert [attempt["status"] for attempt in nudged["attempts"]] == ["no_sql", "ok"]
    assert client.requests[1]["messages"][2] == {"role": "user", "content": FEEDBACK["no_sql"]}

    for stop in ("max_tokens", "refusal"):
        cut = ScriptedClient([said(GOOD, stop=stop), said(GOOD)])
        outcome = answer(cut, "List the names", shop, "reflexion")
        assert (outcome["sql"], outcome["status"], outcome["lesson"]) == (None, "no_sql", None)
        assert len(cut.requests) == 1 and stop in outcome["attempts"][0]["error"]


def test_reflexion_writes_one_lesson_after_a_failure(shop):
    client = ScriptedClient([said(BAD), said(GOOD), said(text="  Lesson: The items table\n has no colour column. ")])
    outcome = answer(client, "List the names", shop, "reflexion", ["Prices are in rupees."])
    assert outcome["lesson"]["text"] == "The items table has no colour column." and outcome["lesson"]["output_tokens"] == 500
    assert outcome["lessons_used"] == ["Prices are in rupees."] and "- Prices are in rupees." in client.requests[0]["messages"][0]["content"]
    assert [attempt["status"] for attempt in outcome["attempts"]] == ["error", "ok"] and outcome["sql"] == GOOD

    tool_result, note = client.requests[2]["messages"][-1]["content"]
    assert client.requests[2]["tool_choice"] == NO_CALL and note["text"] == LESSON_REQUEST
    assert tool_result["content"].startswith("Rows: 2") and not tool_result["is_error"]

    clean = ScriptedClient([said(GOOD)])
    assert answer(clean, "List the names", shop, "reflexion")["lesson"] is None and len(clean.requests) == 1


def test_every_request_uses_the_same_fixed_settings(shop):
    client = ScriptedClient([said(BAD), said(GOOD), said(text="A lesson.")])
    answer(client, "List the names", shop, "reflexion")
    for request in client.requests:
        assert {key: request[key] for key in REQUEST} == REQUEST
        assert "temperature" not in request and set(request) == {*REQUEST, "tool_choice", "messages"}
    assert [request["tool_choice"] for request in client.requests] == [ONE_CALL, ONE_CALL, NO_CALL]
    assert (REQUEST["model"], REQUEST["output_config"], REQUEST["tools"][0]["strict"]) == ("claude-sonnet-5-5", {"effort": "high"}, True)


def test_run_log_holds_every_condition_and_keeps_memories_apart(world):
    client = ScriptedClient(scripted_model)
    records = run_mini(world, client)
    assert [(r["qid"], r["language"], r["mode"]) for r in records] == [(q[0], language, mode) for q in QUESTIONS for language in LANGUAGES for mode in MODES]
    assert all(record["prompt"] == PROMPT_ID and record["model"] == MODEL for record in records)
    by_key = {(r["qid"], r["language"], r["mode"]): r for r in records}

    assert [attempt["status"] for attempt in by_key["M1", "ur", "single"]["attempts"]] == ["error"]
    assert [attempt["status"] for attempt in by_key["M1", "ur", "correction"]["attempts"]] == ["error", "ok"]
    assert by_key["M1", "en", "reflexion"]["lesson"]["text"] == "Lesson from: List the broken item names"
    assert by_key["M1", "en", "correction"]["lesson"] is None

    # A lesson reaches only the reflexion mode, in its own language, on its own database
    assert by_key["M2", "en", "reflexion"]["lessons_used"] == ["Lesson from: List the broken item names"]
    assert by_key["M2", "ur", "reflexion"]["lessons_used"] == ["Lesson from: Broken items ke naam batao"]
    assert by_key["M3", "en", "reflexion"]["lessons_used"] == by_key["M2", "en", "correction"]["lessons_used"] == []

    # Three requests in the reflexion run: two attempts and the lesson
    assert run_cost(by_key["M1", "en", "reflexion"]) == pytest.approx(3 * (1000 * 2 + 500 * 10) / 1_000_000)
    assert "GOLD ANSWER" not in str([request["messages"] for request in client.requests])

    sent = len(client.requests)
    assert run_mini(world, client) == records and len(client.requests) == sent


def test_a_stopped_run_continues_with_the_same_memory(world, monkeypatch, capsys):
    client = ScriptedClient(scripted_model)
    assert len(run_mini(world, client, limit=1)) == len(LANGUAGES) * len(MODES)
    resumed = {(r["qid"], r["language"], r["mode"]): r for r in run_mini(world, client)}
    assert len(resumed) == 18 and resumed["M2", "ur", "reflexion"]["lessons_used"] == ["Lesson from: Broken items ke naam batao"]

    assert len(run_mini(world, ScriptedClient(scripted_model), name="tight", budget=0.001)) == 6
    assert "Raise --budget" in capsys.readouterr().out

    monkeypatch.setattr(agent, "PROMPT_ID", "another-prompt")
    with pytest.raises(SystemExit, match="another prompt"):
        run_mini(world, client)
