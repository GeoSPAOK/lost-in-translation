"""Tests for the demo of spec 10: the shop database, its questions, the validation run and the chat page. No test calls the API."""

import shutil

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from test_agent import ScriptedClient, said
from test_guard import named, read_reply

from text2sql import agent
from text2sql.agent import PROMPT_ID, read_runs
from text2sql.config import DEMO_DIR, MODES, RESULTS_DIR, ROOT
from text2sql.db import run_query
from text2sql.evaluation import score_runs
from text2sql.guard import READER_TOOL
from text2sql.shop import CUSTOMERS, NEVER_SOLD, PRODUCTS, QUESTION_FILE, SALES, SHOP, build_shop, main, shop_questions
from text2sql.spider import database_path
from text2sql.translation import read_sheet

TABLES = ("products", "customers", "sales", "sale_items")


def page_model(sql=None, text=None, **reading):
    """A scripted model for the page: the request with the tool of the reader gets a reading, every other one is the agent."""
    read = read_reply(**{"english": "How many products are in the shop?", **reading})
    return lambda request: read if request["tools"][0]["name"] == READER_TOOL["name"] else said(sql, text)


def test_the_shop_is_built_the_same_way_every_time(tmp_path):
    first, second = (build_shop(tmp_path / name / "shop.sqlite") for name in ("one", "two"))
    rows = {table: run_query(first, f"SELECT * FROM {table}")["rows"] for table in TABLES}
    assert all(rows[table] == run_query(second, f"SELECT * FROM {table}")["rows"] for table in TABLES)
    assert [len(rows[table]) for table in TABLES[:3]] == [len(PRODUCTS), len(CUSTOMERS), SALES]
    assert all("2026-01-01" <= day <= "2026-06-30" for _, _, day, _ in rows["sales"])
    # Every sale has an item, every item points at a sale and a product, and one product is never sold
    assert {item[0] for item in rows["sale_items"]} == {sale[0] for sale in rows["sales"]}
    assert {item[1] for item in rows["sale_items"]} == {product[0] for product in PRODUCTS} - {NEVER_SOLD}
    assert run_query(first, "DELETE FROM sales")["status"] == "blocked"


def test_the_real_questions_have_a_gold_answer_without_a_tie():
    path = build_shop(database_path(SHOP, DEMO_DIR))
    table = shop_questions()
    assert 10 <= len(table) <= 20 and table["qid"].is_unique and (table["problems"] == "").all()
    assert table["question_ur"].map(str.isascii).all() and set(table["difficulty"]) == {"easy", "medium", "hard"}
    # A question that asks for the one top row must have one: no two products share the top price or the top units
    tops = ["SELECT price FROM products ORDER BY price DESC LIMIT 2", "SELECT sum(quantity) FROM sale_items GROUP BY product_id ORDER BY 1 DESC LIMIT 2"]
    assert all(first != second for (first,), (second,) in (run_query(path, sql)["rows"] for sql in tops))


def test_main_goes_from_the_review_to_the_scored_validation(tmp_path, capsys):
    demo = tmp_path / "demo"
    demo.mkdir()
    (tmp_path / "results").mkdir()
    shutil.copy(DEMO_DIR / QUESTION_FILE, demo / QUESTION_FILE)
    folders = {"demo_dir": demo, "runs_dir": tmp_path / "runs", "results_dir": tmp_path / "results"}
    sheet = read_sheet(demo / QUESTION_FILE).assign(reviewed="")
    sheet.to_csv(demo / QUESTION_FILE, index=False)
    main(**folders)
    out = capsys.readouterr().out
    assert database_path(SHOP, demo).exists() and f"0 of {len(sheet)} rows marked yes" in out and not (demo / "shop_ur.csv").exists()

    sheet.assign(reviewed="yes").to_csv(demo / QUESTION_FILE, index=False)
    main(**folders)
    asked = pd.read_csv(demo / "shop_ur.csv")
    assert list(asked["question"]) == list(sheet["question_ur"]) and set(asked["db_id"]) == {SHOP}
    assert list(pd.read_csv(demo / "shop_en.csv")["gold_sql"]) == list(sheet["gold_sql"])
    assert "--run asks the questions" in capsys.readouterr().out and not read_runs(SHOP, tmp_path / "runs")

    # A scripted model that answers every question with its gold SQL: all three modes come out right
    gold = dict(zip(sheet["question_ur"], sheet["gold_sql"]))
    client = ScriptedClient(lambda request: said(gold[request["messages"][0]["content"].split("<question>\n")[1].split("\n</question>")[0]]))
    main(**folders, run=True, client=client, workers=1)
    runs = read_runs(SHOP, tmp_path / "runs")
    assert len(runs) == len(sheet) * len(MODES) and {run["language"] for run in runs} == {"ur"}
    scores = pd.read_csv(tmp_path / "results" / "shop_scores.csv")
    assert len(scores) == len(runs) and scores["correct"].all() and "Scores: shop_scores.csv" in capsys.readouterr().out


def test_the_chat_page_answers_a_question_and_survives_a_failed_request(monkeypatch):
    build_shop(database_path(SHOP, DEMO_DIR))
    client = ScriptedClient(page_model("SELECT count(*) FROM products"))
    monkeypatch.setattr(agent, "make_client", lambda: client)
    page = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not page.exception and page.title[0].value == "Dukaan Chat" and len(page.dataframe) == 0
    # The sidebar says what the shop holds before anything is asked
    assert any("2026-01-02 to 2026-06-30" in note.value for note in page.markdown) and any("Shirts: " in note.value for note in page.markdown)
    page.chat_input[0].set_value("Dukaan mein kitne products hain?").run()
    assert not page.exception and page.dataframe[0].value.to_numpy().tolist() == [[len(PRODUCTS)]]
    assert "SELECT count(*) FROM products" in [code.value for code in page.code]
    # The English wording stands above the answer, and the agent got the question as it was typed and nothing of the reading
    assert any(note.value == "**In English:** How many products are in the shop?" for note in page.markdown)
    asked = client.requests[1]["messages"][0]["content"]
    assert len(client.requests) == 2 and "Dukaan mein kitne products hain?" in asked and "How many products" not in asked and "<catalogue>" not in asked
    # Two requests of 1,000 input and 500 output tokens at the price of the generator: the reader and the statement
    assert page.metric[0].value == "1.40 cents" and page.session_state["turns"][0]["mode"] == "correction"

    def no_client():
        raise RuntimeError("no key")

    # A failed request is said in plain words, with the kind of error in small print
    monkeypatch.setattr(agent, "make_client", no_client)
    broken = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    broken.chat_input[0].set_value("Kitne customers hain?").run()
    assert not broken.exception and "Service temporarily unavailable." in broken.warning[0].value and len(broken.dataframe) == 0
    assert any("RuntimeError" in note.value for note in broken.caption)


def test_the_chat_page_checks_a_question_against_the_shop_before_it_answers(monkeypatch):
    build_shop(database_path(SHOP, DEMO_DIR))

    def visit(question, model):
        client = ScriptedClient(model)
        monkeypatch.setattr(agent, "make_client", lambda: client)
        page = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
        # These checks are about stopping, which is off by default since the attempts view
        page.sidebar.toggle[1].set_value(True).run()
        page.chat_input[0].set_value(question).run()
        assert not page.exception
        return page, client

    # A product the shop does not carry: the message with the categories, and nothing goes to the agent
    page, client = visit("Aap ke paas kitni jackets hain?", page_model(english="How many jackets do you have?", names=[named("jackets", "")]))
    told = page.warning[0].value
    assert "Product not found" in told and "Hamari dukaan mein jackets available nahi hain." in told and "We do not carry jackets." in told and "- Traditional" in told
    assert len(client.requests) == 1 and len(page.dataframe) == 0 and not any(code.value.startswith("SELECT") for code in page.code)
    assert any(note.value == "Product availability checked against the database." for note in page.caption)
    # A stopped question costs the reader alone
    assert page.metric[0].value == "0.70 cents" and any("no statement was sent" in note.value for note in page.caption)

    # A product without stock is answered, with a note beside the rows
    page, client = visit("Wool Cap ka stock kitna hai?", page_model("SELECT stock FROM products WHERE name = 'Wool Cap'", names=[named("Wool Cap", "Wool Cap")]))
    assert page.dataframe[0].value.to_numpy().tolist() == [[0]] and any("Wool Cap is currently out of stock." in note.value for note in page.info) and len(client.requests) == 2

    # A statement that fails gives a plain message, and no table
    page, _ = visit("Kitne customers hain?", page_model("SELECT nothing FROM nowhere"))
    assert "Unable to retrieve the information." in page.warning[0].value and "nowhere" not in page.warning[0].value and len(page.dataframe) == 0

    # A sum over no rows has no value: the page says so, shows no table, and shows an English question once
    page, _ = visit("how many socks were sold", page_model("SELECT sum(quantity) FROM sale_items WHERE 1 = 0", english="How many socks were sold?"))
    assert any("No matching records were found." in note.value for note in page.info) and len(page.dataframe) == 0 and not any("In English" in note.value for note in page.markdown)

    # A cell without a value inside a table reads as words
    page, _ = visit("Sab products ki sales?", page_model("SELECT 'Wool Cap', NULL"))
    assert page.dataframe[0].value.to_numpy().tolist() == [["Wool Cap", "no value"]]

    # A city, a way to pay and a month that the shop holds are all named as checked
    page, _ = visit("March 2026 mein Lahore ke customers ne Cash se kitni sales ki?", page_model("SELECT count(*) FROM sales", names=[named("Lahore", "Lahore", "city"), named("Cash", "Cash", "payment")], first_month="2026-03"))
    assert page.dataframe[0].value.to_numpy().tolist() == [[SALES]] and any(note.value == "Cities, payment methods and sales period checked against the database." for note in page.caption)
    # A city without customers stops the question, with the cities of the shop
    page, client = visit("Peshawar mein kitne customers hain?", page_model(names=[named("Peshawar", "", "city")]))
    assert "The shop has no customers in Peshawar." in page.warning[0].value and "- Lahore" in page.warning[0].value and len(client.requests) == 1

    # Without a reading the page still answers, and says that nothing was checked
    page, client = visit("Kitne customers hain?", lambda request: said("SELECT count(*) FROM customers"))
    assert page.dataframe[0].value.to_numpy().tolist() == [[len(CUSTOMERS)]] and any("could not be checked" in note.value for note in page.caption)


def test_the_real_validation_log_is_complete_and_scores_as_saved():
    runs = read_runs(SHOP)
    if not runs:
        pytest.skip("The validation runs of spec 10 are not made yet")
    build_shop(database_path(SHOP, DEMO_DIR))
    table = shop_questions()
    wording = dict(zip(table["qid"], table["question_ur"]))
    assert len(runs) == len(wording) * len(MODES) and {run["prompt"] for run in runs} == {PROMPT_ID}
    assert all(run["language"] == "ur" and run["question"] == wording[run["qid"]] for run in runs)
    # Scoring the log again must give the saved file
    scores = score_runs(SHOP, benchmark_dir=DEMO_DIR, raw_dir=DEMO_DIR)
    assert scores.astype(str).equals(pd.read_csv(RESULTS_DIR / "shop_scores.csv").astype(str))


def test_the_hosted_page_asks_for_its_password_and_stops_at_its_limits(monkeypatch):
    build_shop(database_path(SHOP, DEMO_DIR))
    client = ScriptedClient(lambda request: said("SELECT count(*) FROM products"))
    monkeypatch.setattr(agent, "make_client", lambda: client)
    monkeypatch.setenv("APP_PASSWORD", "khul ja")
    page = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    # Without the password there is no place to type a question
    assert not page.exception and len(page.chat_input) == 0 and len(page.button) == 0
    page.text_input[0].set_value("wrong").run()
    assert "Wrong password" in page.error[0].value and len(page.chat_input) == 0
    page.text_input[0].set_value("khul ja").run()
    assert not page.exception and len(page.chat_input) == 1 and len(page.text_input) == 0

    # A visit that has used its questions gets a notice, and nothing is sent
    page.session_state["asked"] = 10
    page.chat_input[0].set_value("Kitne customers hain?").run()
    assert "limit is reached" in page.warning[0].value and client.requests == []

    # The same holds when all visitors together have used the questions of the day
    monkeypatch.delenv("APP_PASSWORD")
    monkeypatch.setenv("QUESTIONS_PER_DAY", "0")
    full = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    full.chat_input[0].set_value("Kitne customers hain?").run()
    assert not full.exception and "limit is reached" in full.warning[0].value and client.requests == [] and len(full.dataframe) == 0
