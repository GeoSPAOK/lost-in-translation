"""Tests for the attempts view of the chat page: every attempt with its SQL, the self-correction note and the memory. No test calls the API."""

from streamlit.testing.v1 import AppTest
from test_agent import ScriptedClient, said
from test_shop import page_model

from text2sql import agent
from text2sql.config import DEMO_DIR, ROOT
from text2sql.shop import SHOP, build_shop
from text2sql.spider import database_path

WRONG = "SELECT name FROM customers WHERE city = 'lahore'"
RIGHT = "SELECT name FROM customers WHERE city = 'Lahore'"
LESSON = "City names are stored with a capital first letter, such as Lahore."


def fixing_model(request):
    """Sends a statement with no rows first, then the corrected one, and writes a lesson when asked."""
    if request["tool_choice"]["type"] == "none":
        return said(text=LESSON)
    tries = sum(message["role"] == "assistant" for message in request["messages"])
    return said(WRONG if tries == 0 else RIGHT)


def open_page(monkeypatch, model, mode, guarded=False, stopping=False):
    build_shop(database_path(SHOP, DEMO_DIR))
    client = ScriptedClient(model)
    monkeypatch.setattr(agent, "make_client", lambda: client)
    page = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    page.sidebar.radio[0].set_value(mode).run()
    page.sidebar.toggle[0].set_value(guarded).run()
    if stopping:
        page.sidebar.toggle[1].set_value(True).run()
    return page, client


def test_self_correction_with_memory_shows_each_attempt_and_stores_its_lesson(monkeypatch):
    page, client = open_page(monkeypatch, fixing_model, "reflexion")
    page.chat_input[0].set_value("lahore ke customers ke naam batao").run()
    assert not page.exception
    # Both statements show, the failed one first, with the note sent back and the reason the loop ended
    codes = [code.value for code in page.code]
    assert WRONG in codes and RIGHT in codes and codes.index(WRONG) < codes.index(RIGHT)
    text = " ".join(note.value for note in page.markdown)
    assert "Attempt 1 of 3:" in text and "ran, but returned no rows" in text and "Attempt 2 of 3:" in text and "Accepted: the statement returned rows." in text
    assert any("Self-correction, sent back to the model:" in note.value and "returned no rows" in note.value for note in page.info)
    assert any("attempts: 2 of at most 3 | retries: 1" in note.value for note in page.caption)
    assert any(LESSON in note.value for note in page.success) and page.session_state["lessons"] == [LESSON]
    # With the check off no reader request is sent: two attempts and one lesson
    assert len(client.requests) == 3

    # The next question reads the lesson, and the page says so
    page.chat_input[0].set_value("Karachi ke kitne customers hain?").run()
    assert not page.exception and LESSON in client.requests[3]["messages"][0]["content"]
    assert any("Memory read before answering: 1 lessons" in box.label for box in page.expander)


def test_a_confirmed_empty_result_and_a_single_failed_attempt_still_show_their_sql(monkeypatch):
    empty = "SELECT sale_id FROM sales WHERE sale_date LIKE '2026-12%'"
    page, _ = open_page(monkeypatch, lambda request: said(text="No rows is right.") if request["tool_choice"]["type"] == "none" else said(empty), "correction")
    page.chat_input[0].set_value("December 2026 ki sales ki ids batao").run()
    assert not page.exception and [code.value for code in page.code].count(empty) == 2
    assert any("Confirmed: the model sent the same statement again" in note.value for note in page.markdown)

    broken = "SELECT nothing FROM nowhere"
    page, _ = open_page(monkeypatch, page_model(broken), "single")
    page.chat_input[0].set_value("Kitne customers hain?").run()
    assert not page.exception and broken in [code.value for code in page.code]
    assert any("SQL error" in note.value for note in page.markdown) and any("Single attempt mode never retries" in note.value for note in page.markdown)
    assert any("Error from the database:" in note.value for note in page.caption)


def test_with_the_check_on_a_stopped_question_says_no_statement_was_sent(monkeypatch):
    from test_guard import named

    page, client = open_page(monkeypatch, page_model(english="How many jackets?", names=[named("jackets", "")]), "correction", guarded=True, stopping=True)
    page.chat_input[0].set_value("Kitni jackets hain?").run()
    assert not page.exception and len(client.requests) == 1 and not any(code.value.startswith("SELECT") for code in page.code)
    assert any("no statement was sent" in note.value for note in page.caption)


def test_by_default_the_agent_answers_even_when_the_check_finds_a_problem(monkeypatch):
    from test_guard import named

    sql = "SELECT name FROM products WHERE name LIKE '%jacket%'"
    page, client = open_page(monkeypatch, page_model(sql, english="How many jackets are there in Quetta?", names=[named("jackets", ""), named("Quetta", "", "city")]), "correction", guarded=True)
    page.chat_input[0].set_value("quetta mein kitni jackets haan ?").run()
    assert not page.exception and "Product not found" in " ".join(box.value for box in page.warning)
    # The warning stays, and the SQL and attempts of the agent still show below it
    assert sql in [code.value for code in page.code] and len(client.requests) > 1
    assert any("the agent was still asked" in note.value for note in page.caption)
