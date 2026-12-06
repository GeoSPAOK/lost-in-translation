"""Tests for the demo of spec 10: the shop database, its questions, the validation run and the chat page. No test calls the API."""

import shutil

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from test_agent import ScriptedClient, said

from text2sql import agent
from text2sql.agent import PROMPT_ID, read_runs
from text2sql.config import DEMO_DIR, MODES, RESULTS_DIR, ROOT
from text2sql.db import run_query
from text2sql.evaluation import score_runs
from text2sql.shop import CUSTOMERS, NEVER_SOLD, PRODUCTS, QUESTION_FILE, SALES, SHOP, build_shop, main, shop_questions
from text2sql.spider import database_path
from text2sql.translation import read_sheet

TABLES = ("products", "customers", "sales", "sale_items")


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
    monkeypatch.setattr(agent, "make_client", lambda: ScriptedClient(lambda request: said("SELECT count(*) FROM products")))
    page = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not page.exception and page.title[0].value == "Dukaan Chat" and len(page.dataframe) == 0
    page.chat_input[0].set_value("Dukaan mein kitne products hain?").run()
    assert not page.exception and page.dataframe[0].value.to_numpy().tolist() == [[len(PRODUCTS)]]
    assert "SELECT count(*) FROM products" in [code.value for code in page.code]
    # One request of 1,000 input and 500 output tokens at the price of the generator
    assert page.metric[0].value == "0.70 cents" and page.session_state["turns"][0]["mode"] == "correction"

    def no_client():
        raise RuntimeError("no key")

    monkeypatch.setattr(agent, "make_client", no_client)
    broken = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    broken.chat_input[0].set_value("Kitne customers hain?").run()
    assert not broken.exception and "The request failed, RuntimeError" in broken.error[0].value and len(broken.dataframe) == 0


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
