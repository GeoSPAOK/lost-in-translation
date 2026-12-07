"""Tests for the guard of the chat page (spec 14): the records, the reader request and every finding. No test calls the API."""

import pytest
from anthropic.types import Message
from test_agent import ScriptedClient, said

from text2sql import agent
from text2sql.agent import CHECKS_ID, PROMPT_ID, VERIFIER_ID
from text2sql.config import MODEL
from text2sql.guard import MESSAGES, READER_REQUEST, READER_TOOL, catalogue, check_reading, explain_result, read_question, same_name, shop_records
from text2sql.shop import CUSTOMERS, PAYMENTS, PRODUCTS, SALES, build_shop

PERIOD = "2026-01-02 to 2026-06-30"


def reading(**fields):
    """A reading of the reader with nothing in it, changed by the fields given."""
    return {"english": "", "kind": "question", "names": [], "first_month": "", "last_month": "", "unclear": "", **fields}


def named(said, match, kind="product"):
    """One name of a reading: the words of the visitor, the kind of name and the catalogue entry the reader gave."""
    return {"said": said, "kind": kind, "match": match}


def read_reply(**fields):
    """One scripted response of the reader: a call of its tool with a reading."""
    call = {"type": "tool_use", "id": "toolu_1", "name": READER_TOOL["name"], "input": reading(**fields)}
    usage = {"input_tokens": 1000, "output_tokens": 500}
    return Message.model_validate({"id": "msg_1", "type": "message", "role": "assistant", "model": MODEL, "content": [call], "stop_reason": "tool_use", "stop_sequence": None, "usage": usage})


@pytest.fixture(scope="module")
def records(tmp_path_factory):
    return shop_records(build_shop(tmp_path_factory.mktemp("shop") / "shop.sqlite"))


def check(records, *names, **fields):
    """The findings of one reading as kind and English line, and what was checked."""
    found, checked = check_reading(reading(names=list(names), **fields), records)
    return [(one["kind"], one["english"]) for one in found], checked


def test_the_records_and_the_catalogue_come_from_the_database(records):
    lines = catalogue(records)
    assert lines["Sales"] == [f"{PERIOD} ({SALES} sales)"]
    # One line per category, with every product of the shop in it
    assert [line.split(": ")[0] for line in lines["Products"]] == sorted({product[2] for product in PRODUCTS})
    assert sorted(name for line in lines["Products"] for name in line.split(": ")[1].split(", ")) == sorted(product[1] for product in PRODUCTS)
    assert lines["Cities"] == [", ".join(sorted({customer[2] for customer in CUSTOMERS}))] and lines["Payment methods"] == [", ".join(sorted(PAYMENTS))]
    # Stock and units sold of every product, as the shop was built
    assert {name: stock for name, _, stock, _ in records["products"]} == {product[1]: product[4] for product in PRODUCTS}
    assert [name for name, _, _, sold in records["products"] if sold == 0] == ["Embroidered Kurta"]


def test_a_question_is_stopped_when_the_shop_cannot_answer_it(records):
    # A kind of product the shop does not carry, with the categories it does carry
    found, checked = check_reading(reading(names=[named("jackets", "")]), records)
    assert [(one["kind"], one["stops"]) for one in found] == [("not_found", True)] and checked == ["product availability"]
    assert found[0]["english"] == "We do not carry jackets." and found[0]["urdu"] == "Hamari dukaan mein jackets available nahi hain."
    assert found[0]["detail"] == "Available categories:\n- Accessories\n- Shirts\n- Shoes\n- Traditional\n- Trousers"
    # A catalogue entry that the reader names counts only when the database holds it, and only for its own kind of name
    assert check(records, named("leather jacket", "Leather Jacket"))[0] == [("not_found", "We do not carry leather jacket.")]
    assert check(records, named("Lahore", "Lahore"))[0] == [("not_found", "We do not carry Lahore.")]
    # A city without customers and a way to pay that the shop does not have, each with what the shop does have
    found, checked = check_reading(reading(names=[named("Peshawar", "", "city"), named("EasyPaisa", "", "payment")]), records)
    assert [(one["kind"], one["stops"], one["english"]) for one in found] == [("no_city", True, "The shop has no customers in Peshawar."), ("no_payment", True, "EasyPaisa is not a payment method of this shop.")]
    assert found[0]["detail"] == "Cities:\n- Faisalabad\n- Islamabad\n- Karachi\n- Lahore" and found[1]["detail"] == "Payment methods:\n- Card\n- Cash\n- JazzCash"
    assert checked == ["cities", "payment methods"]
    # A name typed wrongly, of each kind
    assert check(records, named("Blu Denim Shrit", "Blue Denim Shirt"))[0] == [("did_you_mean", "Did you mean Blue Denim Shirt?")]
    assert check(records, named("jeens", "Blue Jeans"), named("Karachee", "Karachi", "city"))[0] == [("did_you_mean", "Did you mean Blue Jeans?"), ("did_you_mean", "Did you mean Karachi?")]
    # A period without a sale, a question that asks for a change, one about something else and one that is unclear
    found, checked = check_reading(reading(first_month="2026-11", last_month="2026-11"), records)
    assert [(one["kind"], one["stops"], one["english"], one["detail"]) for one in found] == [("no_sales", True, "No sales records are available for November 2026.", f"Sales records exist from {PERIOD}.")]
    assert checked == ["sales period"]
    assert check(records, named("jackets", ""), kind="change") == ([("read_only", MESSAGES["read_only"][3])], [])
    assert check(records, kind="other") == ([("off_topic", MESSAGES["off_topic"][3])], [])
    found, _ = check_reading(reading(unclear="The question does not say which product is meant."), records)
    assert [(one["kind"], one["stops"], one["detail"]) for one in found] == [("clarify", True, "The question does not say which product is meant.")]
    assert all(MESSAGES[kind][0] for kind in ("not_found", "no_city", "no_payment", "did_you_mean", "no_sales", "clarify", "read_only", "off_topic", "failed", "service"))


def test_a_question_that_can_be_answered_gets_notes_and_is_not_stopped(records):
    # Names the shop holds, in another case, as a plural, as a part of the name or with a space more
    names = [named("shirts", "Shirts"), named("blue jeans", "Blue Jeans"), named("sneaker", "White Sneakers"), named("white shirt", "White Cotton Shirt")]
    names += [named("karachi", "Karachi", "city"), named("jazz cash", "JazzCash", "payment"), named("credit card", "Card", "payment")]
    assert check(records, *names, first_month="2026-03", last_month="2026-03") == ([], ["product availability", "cities", "payment methods", "sales period"])
    # An Urdu ending is no spelling mistake, a letter that is missing or wrong is one
    assert all(same_name(typed, name) for typed, name in (("shirton", "Shirts"), ("shirtein", "Shirts"), ("kurte", "Embroidered Kurta"), ("kurton", "Embroidered Kurta"), ("chappalein", "Peshawari Chappal")))
    assert not any(same_name(typed, name) for typed, name in (("Blu Denim Shirt", "Blue Denim Shirt"), ("wool cup", "Wool Cap"), ("lahor", "Lahore"), ("kurt", "Embroidered Kurta"), ("joote", "Shoes")))
    # Stock 0, no sale yet, and a word of the visitor that is not the word of the shop
    assert check(records, named("wool cap", "Wool Cap"))[0] == [("out_of_stock", "Wool Cap is currently out of stock.")]
    assert check(records, named("kurte", "Embroidered Kurta"))[0] == [("never_sold", "Embroidered Kurta has not been sold yet.")]
    assert check(records, named("joote", "Shoes"), named("naqad", "Cash", "payment"))[0] == [("listed_as", "In this shop joote is listed as Shoes."), ("listed_as", "In this shop naqad is listed as Cash.")]
    # A period that reaches past the sales, a month given once, and a period that is no month at all
    assert check(records, first_month="2026-05", last_month="2026-08")[0] == [("part_period", f"The question covers May 2026 to August 2026, but sales records exist only from {PERIOD}.")]
    assert check(records, first_month="2026-06") == ([], ["sales period"]) and check(records, first_month="last month", last_month="soon") == ([], [])
    found, _ = check_reading(reading(names=[named("wool cap", "Wool Cap"), named("joote", "Shoes")], first_month="2026-05", last_month="2026-08"), records)
    assert found and not any(one["stops"] for one in found)


def test_a_statement_that_failed_or_found_nothing_is_explained():
    def kind(status, rows=(), error=""):
        found = explain_result({"status": status, "rows": [list(row) for row in rows], "error": error})
        return found and (found["kind"], found["stops"], found["detail"])

    assert kind("error", error="no such table: nowhere") == ("failed", True, "no such table: nowhere")
    assert kind("timeout", error="The query was stopped after 10 seconds.")[0] == "failed" and kind("no_sql", error="no tool call")[0] == "failed"
    assert kind("blocked", error="Only read-only SELECT statements are allowed.")[:2] == ("read_only", True)
    # No rows, and one cell without a value, which is what a sum over no rows returns
    assert kind("empty")[:2] == ("no_rows", False) and kind("ok", [(None,)])[:2] == ("no_rows", False)
    # A count of 0 is an answer, and so is a row with one empty cell among others
    assert kind("ok", [(0,)]) is None and kind("ok", [(None, 3)]) is None and kind("ok", [("Wool Cap", 0)]) is None


def test_the_reader_request_is_its_own_and_never_the_request_of_the_agent(records):
    client = ScriptedClient(lambda request: read_reply(english="How many shirts were sold?", names=[named("shirts", "Shirts")]))
    read, entry = read_question(client, "Kitni shirts biki?", records, "2026-12-07")
    assert read["english"] == "How many shirts were sold?" and read["names"] == [named("shirts", "Shirts")] and entry["input_tokens"] == 1000
    sent = client.requests[0]
    asked = sent["messages"][0]["content"]
    # The reader sees the date, the catalogue and the question, and not the schema or the tool of the agent
    assert "<today>2026-12-07</today>" in asked and f"Sales: {PERIOD}" in asked and "Shirts: Blue Denim Shirt" in asked and "<question>\nKitni shirts biki?\n</question>" in asked
    assert sent["tools"] == [READER_TOOL] and sent["system"] == READER_REQUEST["system"] != agent.REQUEST["system"] and "CREATE TABLE" not in asked
    # A reply without a reading gives none: plain text, or the call of another tool
    assert read_question(ScriptedClient(lambda request: said(text="I do not know.")), "Kya?", records, "2026-12-07")[0] is None
    assert read_question(ScriptedClient(lambda request: said("SELECT 1")), "Kya?", records, "2026-12-07")[0] is None
    # Nothing of the experiments moved, and no message holds a long dash
    assert (PROMPT_ID, VERIFIER_ID, CHECKS_ID) == ("d23d9e11970b", "09f096fa063b", "07a31a40de7e")
    assert all(len(words) == 4 and " ".join(words[1:]).isascii() for words in MESSAGES.values())
