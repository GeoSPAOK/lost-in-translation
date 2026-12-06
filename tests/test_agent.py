"""Tests for the agent of specs 04, 06 and 07. A scripted client stands in for the Claude API, so no test costs money."""

import json
import sqlite3
from contextlib import closing

import pandas as pd
import pytest
from anthropic.types import Message

from text2sql import agent
from text2sql.agent import FEEDBACK, LESSON_REQUEST, NO_CALL, ONE_CALL, PROMPT_ID, REQUEST, RETRY, answer, question_prompt, read_runs, run_benchmark, run_cost
from text2sql.agent import OBJECTION, VERDICT_TOOL, VERIFIER_ID, VERIFIER_LESSON_REQUEST, VERIFIER_PROMPT, VERIFIER_REQUEST, review_prompt, run_requests, verifier_id
from text2sql.config import LANGUAGES, MODEL, MODES, PRICES, VERIFIER_MODES
from text2sql.db import schema_text
from text2sql.replay import replay
from text2sql.spider import database_path

GOOD = "SELECT name FROM items"
BAD = "SELECT colour FROM items"
EMPTY = "SELECT name FROM items WHERE price > 9999"
PART = "SELECT name FROM items WHERE price > 500"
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


# Spec 06: the verifier


def judged(verdict, problem="", stop="tool_use"):
    """One scripted verifier response: a verdict through the give_verdict tool."""
    call = {"type": "tool_use", "id": "toolu_2", "name": "give_verdict", "input": {"verdict": verdict, "problem": problem}}
    return Message.model_validate({**said().to_dict(), "content": [call], "stop_reason": stop})


def scripted_reviewed(request):
    """The verifier rejects the first statement of a 'broken' question and accepts every other one."""
    first, last = request["messages"][0]["content"], request["messages"][-1]["content"]
    if request["system"] == VERIFIER_PROMPT:
        return judged("reject", "These are not the broken items.") if "roken" in first and f"<statement>\n{PART}\n</statement>" in first else judged("accept")
    question = first.split("<question>\n")[1].split("\n</question>")[0]
    if isinstance(last, list) and last[-1]["text"] == VERIFIER_LESSON_REQUEST:
        return said(text=f"Lesson from: {question}")
    if "roken" in question and len(request["messages"]) == 1:
        return said(PART)
    return said("SELECT name FROM members" if "members" in first else GOOD)


def test_both_prompts_are_frozen():
    # The test runs were made with these two fingerprints, so neither prompt may change now
    assert (PROMPT_ID, VERIFIER_ID) == ("d23d9e11970b", "09f096fa063b") and verifier_id({**VERIFIER_REQUEST, "model": MODEL}) == VERIFIER_ID
    assert {key for key in REQUEST if REQUEST[key] != VERIFIER_REQUEST[key]} == {"system", "tools"}
    assert VERIFIER_REQUEST["tools"] == [VERDICT_TOOL] and VERDICT_TOOL["strict"] and not set(MODES) & set(VERIFIER_MODES)


def test_an_accepted_statement_ends_the_run_after_one_verdict(shop):
    client = ScriptedClient([said(GOOD), judged("accept")])
    outcome = answer(client, "List the names", shop, "verified")
    assert (outcome["sql"], outcome["status"], outcome["lesson"], len(outcome["attempts"])) == (GOOD, "ok", None, 1)
    assert (outcome["attempts"][0]["review"]["verdict"], outcome["attempts"][0]["review"]["output_tokens"]) == ("accept", 500)

    asked, checked = client.requests
    assert {key: asked[key] for key in REQUEST} == REQUEST
    assert {key: checked[key] for key in VERIFIER_REQUEST} == VERIFIER_REQUEST and checked["tool_choice"] == ONE_CALL
    # The verifier gets the schema, the question, the statement and the result, and nothing else
    asked = question_prompt(schema_text(shop), "List the names")
    assert checked["messages"] == [{"role": "user", "content": f"{asked}\n\n<statement>\n{GOOD}\n</statement>\n\n<result>\nRows: 2\nname\nshirt\ncap\n</result>"}]


def test_a_rejected_statement_goes_back_with_the_objection(shop):
    client = ScriptedClient([said(PART), judged("reject", "The question asks for all items."), said(GOOD), judged("accept")])
    outcome = answer(client, "List the names", shop, "verified")
    assert [attempt["status"] for attempt in outcome["attempts"]] == ["ok", "ok"] and outcome["sql"] == GOOD
    assert [attempt["review"]["verdict"] for attempt in outcome["attempts"]] == ["reject", "accept"]

    history = client.requests[2]["messages"]
    assert [message["role"] for message in history] == ["user", "assistant", "user"]
    tool_result, note = history[2]["content"]
    assert (tool_result["content"], tool_result["is_error"]) == ("Rows: 1\nname\nshirt", False)
    assert note["text"] == OBJECTION.format(problem="The question asks for all items.")
    assert "<objection>\nThe question asks for all items.\n</objection>" in note["text"]
    # The second verdict is asked in a fresh conversation that names the first statement, its rows and its objection
    again = client.requests[3]["messages"]
    tried = f"<earlier>\nStatements tried before this one, each with what it returned:\n\n{PART}\nRows: 1\nname\nshirt\nObjection of the reviewer: The question asks for all items.\n</earlier>"
    assert len(again) == 1 and tried in again[0]["content"]
    assert again[0]["content"] == review_prompt(question_prompt(schema_text(shop), "List the names"), GOOD, "Rows: 2\nname\nshirt\ncap", [(PART, "Rows: 1\nname\nshirt", "The question asks for all items.")])


def test_the_same_statement_again_ends_the_run(shop):
    client = ScriptedClient([said(PART), judged("reject", "Too few rows."), said("  " + PART + " ;")])
    outcome = answer(client, "List the costly items", shop, "verified")
    assert (len(outcome["attempts"]), len(client.requests), client.replies) == (2, 3, [])
    assert outcome["attempts"][1]["review"] is None and outcome["status"] == "ok"


def test_an_empty_result_keeps_the_rule_of_spec_04(shop):
    # No verdict is asked for a result without rows: the same statement again confirms it
    client = ScriptedClient([said(EMPTY), said(EMPTY)])
    outcome = answer(client, "List the items above 9999", shop, "verified")
    assert [attempt["status"] for attempt in outcome["attempts"]] == ["empty", "empty"] and len(client.requests) == 2
    assert [attempt["review"] for attempt in outcome["attempts"]] == [None, None]
    assert client.requests[1]["messages"][2]["content"][1]["text"] == FEEDBACK["empty"]

    # A repaired statement that returns rows is judged like any other
    client = ScriptedClient([said(EMPTY), said(GOOD), judged("accept")])
    outcome = answer(client, "List the names", shop, "verified")
    assert [attempt["status"] for attempt in outcome["attempts"]] == ["empty", "ok"] and client.replies == []
    assert (outcome["attempts"][0]["review"], outcome["attempts"][1]["review"]["verdict"]) == (None, "accept")
    # The verifier is told that the first statement returned nothing, so it does not ask for it again
    assert f"<earlier>\nStatements tried before this one, each with what it returned:\n\n{EMPTY}\nRows: 0\n</earlier>" in client.requests[2]["messages"][0]["content"]


def test_failed_and_last_statements_get_no_verdict(shop):
    client = ScriptedClient([said(BAD), said(PART), judged("reject", "All items."), said(GOOD)])
    outcome = answer(client, "List the names", shop, "verified")
    assert [attempt["status"] for attempt in outcome["attempts"]] == ["error", "ok", "ok"] and client.replies == []
    assert [attempt["review"] and attempt["review"]["verdict"] for attempt in outcome["attempts"]] == [None, "reject", None]
    # The error goes back as in correction mode, and the verifier later sees the failed statement
    assert client.requests[1]["messages"][2]["content"][1]["text"] == RETRY
    assert f"{BAD}\nError: no such column: colour" in client.requests[2]["messages"][0]["content"]

    # Three statements and two verdicts at most
    stubborn = ScriptedClient([said(PART), judged("reject"), said(PART.replace("500", "100")), judged("reject"), said(GOOD)])
    assert len(answer(stubborn, "List the names", shop, "verified")["attempts"]) == VERIFIER_MODES["verified"] == 3
    assert stubborn.replies == [] and len(stubborn.requests) == 5


def test_a_verifier_without_a_verdict_accepts(shop):
    for silent in (said(text="It looks fine."), judged("reject", "Cut short.", stop="max_tokens")):
        client = ScriptedClient([said(GOOD), silent])
        outcome = answer(client, "List the names", shop, "verified")
        assert (len(outcome["attempts"]), len(client.requests)) == (1, 2)
        assert (outcome["attempts"][0]["review"]["verdict"], outcome["attempts"][0]["review"]["problem"]) == (None, "")


def test_verified_reflexion_writes_a_lesson_after_a_rejection(shop):
    client = ScriptedClient([said(PART), judged("reject", "All items."), said(GOOD), judged("accept"), said(text="Lesson: List every item unless a filter is asked.")])
    outcome = answer(client, "List the names", shop, "verified_reflexion", ["Prices are in rupees."])
    assert outcome["lesson"]["text"] == "List every item unless a filter is asked." and outcome["lessons_used"] == ["Prices are in rupees."]
    assert "- Prices are in rupees." in client.requests[0]["messages"][0]["content"]
    tool_result, note = client.requests[4]["messages"][-1]["content"]
    assert note["text"] == VERIFIER_LESSON_REQUEST and tool_result["content"].startswith("Rows: 2")

    # The verifier has no memory, and every request carries the same model settings
    assert [request["system"] == VERIFIER_PROMPT for request in client.requests] == [False, True, False, True, False]
    assert [request["tool_choice"] for request in client.requests] == [ONE_CALL, ONE_CALL, ONE_CALL, ONE_CALL, NO_CALL]
    for request in client.requests:
        assert "temperature" not in request and set(request) == {*REQUEST, "tool_choice", "messages"}
        assert all(request[key] == REQUEST[key] for key in ("model", "max_tokens", "thinking", "output_config"))
        assert request["system"] != VERIFIER_PROMPT or "rupees" not in str(request["messages"])

    clean = ScriptedClient([said(GOOD), judged("accept")])
    assert answer(clean, "List the names", shop, "verified_reflexion")["lesson"] is None and len(clean.requests) == 2
    # Without memory a rejection writes no lesson
    plain = ScriptedClient([said(PART), judged("reject", "All items."), said(GOOD), judged("accept")])
    assert answer(plain, "List the names", shop, "verified")["lesson"] is None and plain.replies == []


def test_verifier_run_log_has_its_own_modes_stamp_and_memory(world):
    client = ScriptedClient(scripted_reviewed)
    records = run_mini(world, client, name="mini_verified", verifier=True)
    assert [(r["qid"], r["language"], r["mode"]) for r in records] == [(q[0], language, mode) for q in QUESTIONS for language in LANGUAGES for mode in VERIFIER_MODES]
    assert all(record["prompt"] == f"{PROMPT_ID}+{VERIFIER_ID}" and record["model"] == MODEL for record in records)
    by_key = {(r["qid"], r["language"], r["mode"]): r for r in records}

    rejected = by_key["M1", "ur", "verified"]
    assert [attempt["sql"] for attempt in rejected["attempts"]] == [PART, GOOD] and rejected["lesson"] is None
    assert [attempt["review"]["verdict"] for attempt in rejected["attempts"]] == ["reject", "accept"]
    assert by_key["M1", "en", "verified_reflexion"]["lesson"]["text"] == "Lesson from: List the broken item names"

    # A lesson reaches only the memory mode, in its own language, on its own database
    assert by_key["M2", "en", "verified_reflexion"]["lessons_used"] == ["Lesson from: List the broken item names"]
    assert by_key["M2", "ur", "verified_reflexion"]["lessons_used"] == ["Lesson from: Broken items ke naam batao"]
    assert by_key["M3", "en", "verified_reflexion"]["lessons_used"] == by_key["M2", "en", "verified"]["lessons_used"] == []

    # Five requests in the memory run: two statements, two verdicts and the lesson
    assert len(run_requests(by_key["M1", "en", "verified_reflexion"])) == 5
    assert run_cost(by_key["M1", "en", "verified_reflexion"]) == pytest.approx(5 * (1000 * 2 + 500 * 10) / 1_000_000)
    assert "GOLD ANSWER" not in str([request["messages"] for request in client.requests])

    sent = len(client.requests)
    assert run_mini(world, client, name="mini_verified", verifier=True) == records and len(client.requests) == sent
    # Without a name the verifier experiment writes to its own folder
    folders = {"benchmark_dir": world / "benchmark", "runs_dir": world / "runs", "raw_dir": world / "raw"}
    assert run_benchmark("mini", verifier=True, limit=0, client=client, **folders).parent.name == "mini_verified"


def test_the_two_experiments_never_share_a_log(world):
    run_mini(world, ScriptedClient(scripted_model), limit=1)
    with pytest.raises(SystemExit, match="another prompt"):
        run_mini(world, ScriptedClient(scripted_reviewed), verifier=True)
    run_mini(world, ScriptedClient(scripted_reviewed), name="mini_verified", verifier=True, limit=1)
    with pytest.raises(SystemExit, match="another prompt"):
        run_mini(world, ScriptedClient(scripted_model), name="mini_verified")


# Spec 07: another model as verifier


def test_the_verifier_can_be_another_model(world):
    other = {**VERIFIER_REQUEST, "model": "claude-opus-5-5"}
    client = ScriptedClient(scripted_reviewed)
    records = run_mini(world, client, name="mini_opus", verifier_model="claude-opus-5-5")
    assert [(r["qid"], r["language"], r["mode"]) for r in records] == [(q[0], language, mode) for q in QUESTIONS for language in LANGUAGES for mode in VERIFIER_MODES]

    # Only the verifier changes its model, and its request changes in nothing else
    verdicts = [request for request in client.requests if request["system"] == VERIFIER_PROMPT]
    assert verdicts and all({key: request[key] for key in other} == other for request in verdicts)
    assert all(request["model"] == MODEL for request in client.requests if request["system"] != VERIFIER_PROMPT)
    assert {key for key in other if other[key] != VERIFIER_REQUEST[key]} == {"model"}

    # The log carries its own stamp, and every entry names the model of its request
    assert {record["prompt"] for record in records} == {f"{PROMPT_ID}+{verifier_id(other)}"} and verifier_id(other) != VERIFIER_ID
    run = {(r["qid"], r["language"], r["mode"]): r for r in records}["M1", "en", "verified_reflexion"]
    assert [attempt["model"] for attempt in run["attempts"]] == [MODEL, MODEL] and run["lesson"]["model"] == MODEL
    assert [attempt["review"]["model"] for attempt in run["attempts"]] == ["claude-opus-5-5", "claude-opus-5-5"]
    # Two statements and the lesson at the price of the generator, two verdicts at the price of the verifier
    assert (PRICES[MODEL], PRICES["claude-opus-5-5"]) == ((2.0, 10.0), (4.0, 20.0))
    assert run_cost(run) == pytest.approx((3 * (1000 * 2 + 500 * 10) + 2 * (1000 * 4 + 500 * 20)) / 1_000_000)

    # The logs of two verifiers never mix, and a model without a price is refused before any request
    with pytest.raises(SystemExit, match="another prompt"):
        run_mini(world, ScriptedClient(scripted_reviewed), name="mini_opus", verifier=True)
    silent = ScriptedClient(scripted_reviewed)
    with pytest.raises(SystemExit, match="no list price"):
        run_mini(world, silent, name="mini_other", verifier_model="some-model")
    assert silent.requests == []


def test_replay_sends_logged_first_statements_to_another_verifier(world):
    folders = {"runs_dir": world / "runs", "raw_dir": world / "raw", "results_dir": world / "results"}
    runs = run_mini(world, ScriptedClient(scripted_reviewed), name="mini_verified", verifier=True)
    # Scores of the source run: the first statements of M1 count as wrong, every other one as right
    about = [{key: run[key] for key in ("qid", "language", "mode", "db_id", "difficulty")} for run in runs]
    scores = [{**row, "first_correct": row["qid"] != "M1", "first_verdict": run["attempts"][0]["review"]["verdict"]} for row, run in zip(about, runs)]
    (world / "results").mkdir()
    pd.DataFrame(scores).to_csv(world / "results" / "mini_verified_scores.csv", index=False)

    other = {**VERIFIER_REQUEST, "model": "claude-opus-5-5"}
    client = ScriptedClient(lambda request: judged("reject", "Not the right rows."))
    table = replay("claude-opus-5-5", "mini_replay", source="mini_verified", workers=1, client=client, **folders)
    # Every wrong statement and as many right ones in each language: 2 and 2 of the 6 logged runs per language
    assert len(client.requests) == len(table) == 8
    assert table.groupby("language", sort=False)["first_correct"].agg(["sum", "size"]).to_numpy().tolist() == [[2, 4], [2, 4]]
    assert set(table.loc[~table["first_correct"], "source_verdict"]) == {"reject"} and set(table.loc[table["first_correct"], "source_verdict"]) == {"accept"}
    assert set(table["verdict"]) == {"reject"} and set(table["problem"]) == {"Not the right rows."}

    # A request is the verdict request of spec 06 with another model, and it holds no gold SQL, lesson or earlier statement
    for request in client.requests:
        assert {key: request[key] for key in other} == other and len(request["messages"]) == 1
        assert not any(mark in request["messages"][0]["content"] for mark in ("GOLD ANSWER", "<lessons>", "<earlier>"))
    asked = question_prompt(schema_text(database_path("shop", world / "raw")), runs[0]["question"])
    assert client.requests[0]["messages"][0]["content"] == review_prompt(asked, PART, "Rows: 1\nname\nshirt")

    lines = [json.loads(line) for line in (world / "runs" / "mini_replay" / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 8 and {line["prompt"] for line in lines} == {f"{PROMPT_ID}+{verifier_id(other)}"}
    assert {line["model"] for line in lines} == {"claude-opus-5-5"} and {line["source"] for line in lines} == {"mini_verified"}
    assert len(pd.read_csv(world / "results" / "mini_replay_verdicts.csv")) == 8

    # A second call sends nothing and gives the same table. Another verifier may not write to this log
    assert replay("claude-opus-5-5", "mini_replay", source="mini_verified", client=client, **folders).equals(table) and len(client.requests) == 8
    with pytest.raises(SystemExit, match="another verifier"):
        replay(MODEL, "mini_replay", source="mini_verified", client=client, **folders)
    # With no budget left nothing is sent
    silent = ScriptedClient(lambda request: judged("accept"))
    assert len(replay("claude-opus-5-5", "mini_dry", source="mini_verified", budget=0, client=silent, **folders)) == 0 and silent.requests == []


# Spec 09: a split with languages of its own


def test_a_split_can_run_in_languages_of_its_own(world):
    # A second spelling of the Roman Urdu questions, kept in a file of its own
    spelled = pd.read_csv(world / "benchmark" / "mini_ur.csv")
    spelled.assign(question=spelled["question"].str.replace("batao", "btao")).to_csv(world / "benchmark" / "mini_urv.csv", index=False)
    client = ScriptedClient(scripted_model)
    records = run_mini(world, client, name="mini_spellings", languages=("ur", "urv"))
    assert [(r["qid"], r["language"], r["mode"]) for r in records] == [(q[0], language, mode) for q in QUESTIONS for language in ("ur", "urv") for mode in MODES]
    assert {r["prompt"] for r in records} == {PROMPT_ID} and not any(r["language"] == "en" for r in records)
    by_key = {(r["qid"], r["language"], r["mode"]): r for r in records}
    assert (by_key["M1", "ur", "single"]["question"], by_key["M1", "urv", "single"]["question"]) == ("Broken items ke naam batao", "Broken items ke naam btao")
    # Each spelling has a memory of its own: a lesson written for one never reaches the other
    assert by_key["M2", "ur", "reflexion"]["lessons_used"] == ["Lesson from: Broken items ke naam batao"]
    assert by_key["M2", "urv", "reflexion"]["lessons_used"] == ["Lesson from: Broken items ke naam btao"]
