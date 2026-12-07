"""Spec 14: the guard of the chat page. It reads a question, checks it against the records of the shop and words every outcome. Demo only."""

import calendar
import difflib
import re

from text2sql.agent import ask, tool_call
from text2sql.config import MODEL
from text2sql.db import run_query

# The reader records how a question reads. It answers nothing, and the agent never sees its reading
READER_PROMPT = """\
You read one question that a visitor typed into the chat page of a small clothing shop. The question is written in English or in Roman Urdu, which is Urdu typed in Latin letters, with no fixed spelling and often mixed with English words.

You never answer the question. You call the read_question tool once and record how the question reads. The message holds today's date, the catalogue of the shop and the question. A program checks your reading against the database afterwards, so record what the visitor wrote and do not guess."""
READER_TOOL = {
    "name": "read_question",
    "description": "Record how the question of the visitor reads. Call it exactly once.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "english": {"type": "string", "description": "The question in plain English. Keep names, numbers and dates as written."},
            "kind": {
                "type": "string",
                "enum": ["question", "change", "other"],
                "description": "question: it asks about the products, stock, prices, customers or sales of the shop. change: it asks to add, change or delete data. other: anything else, such as small talk or another topic.",
            },
            "names": {
                "type": "array",
                "description": "Every product, kind of product, city or payment method the question names. Empty when it names none. A general word for everything the shop sells, such as products, items, cheezein or kapray, is no name and is left out. So is the name of a customer.",
                "items": {
                    "type": "object",
                    "properties": {
                        "said": {"type": "string", "description": "The words of the visitor for it, as typed."},
                        "kind": {"type": "string", "enum": ["product", "city", "payment"], "description": "product: a product or a kind of product. city: a city of customers. payment: a way to pay."},
                        "match": {
                            "type": "string",
                            "description": "The entry of the catalogue that the visitor means, copied exactly from the catalogue: a product name or a category for a product, a city, or a payment method. A misspelled, shortened or Urdu word still gets its catalogue entry. An empty string when the catalogue holds nothing of that kind.",
                        },
                    },
                    "required": ["said", "kind", "match"],
                    "additionalProperties": False,
                },
            },
            "first_month": {"type": "string", "description": "First month of the period the question asks about, as YYYY-MM. Work out words like last month or this year from today's date. An empty string when the question names no period."},
            "last_month": {"type": "string", "description": "Last month of that period, as YYYY-MM. The same as first_month for one month. An empty string when the question names no period."},
            "unclear": {
                "type": "string",
                "description": "An empty string when the question can be answered as it stands. Otherwise one short English sentence that says what the visitor must make clear. Use it only when the question points at one product, customer or period without saying which, for example the price of 'it' with no product named. A question about a whole category or about everything is clear.",
            },
        },
        "required": ["english", "kind", "names", "first_month", "last_month", "unclear"],
        "additionalProperties": False,
    },
}
READER_REQUEST = {"model": MODEL, "max_tokens": 2000, "system": READER_PROMPT, "tools": [READER_TOOL], "thinking": {"type": "adaptive"}, "output_config": {"effort": "low"}}
# What a question is checked against. Each statement runs through the read-only SQL tool
RECORDS = {
    "products": "SELECT name, category, stock, (SELECT COUNT(*) FROM sale_items WHERE sale_items.product_id = products.product_id) FROM products ORDER BY category, name",
    "months": "SELECT DISTINCT substr(sale_date, 1, 7) FROM sales ORDER BY 1",
    "days": "SELECT MIN(sale_date), MAX(sale_date), COUNT(*) FROM sales",
    "cities": "SELECT DISTINCT city FROM customers ORDER BY 1",
    "payments": "SELECT DISTINCT payment_method FROM sales ORDER BY 1",
}
# From this likeness on, two spellings count as one name typed wrongly and not as two different words
CLOSE = 0.7
MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
# Every finding: whether it stops the answer, its title, its line in Roman Urdu and its line in English.
# The Roman Urdu lines are drafts of a language model, for the owner to correct
MESSAGES = {
    "not_found": (True, "Product not found", "Hamari dukaan mein {said} available nahi hain.", "We do not carry {said}."),
    "no_city": (True, "City not found", "Hamari dukaan ka {said} mein koi customer nahi hai.", "The shop has no customers in {said}."),
    "no_payment": (True, "Payment method not found", "{said} hamari dukaan ka payment method nahi hai.", "{said} is not a payment method of this shop."),
    "did_you_mean": (True, "Check the name", "Kya aap ka matlab {match} hai?", "Did you mean {match}?"),
    "no_sales": (True, "No records for this period", "{period} ke liye koi sales record mojood nahi hai.", "No sales records are available for {period}."),
    "clarify": (True, "Please clarify", "Meharbani kar ke batayein ke aap kis cheez ki baat kar rahe hain.", "Please clarify which product you mean."),
    "read_only": (True, "Read only", "Yeh page data sirf parh sakta hai, usay badal nahi sakta.", "This page can only read the data. It cannot add, change or delete records."),
    "off_topic": (True, "Outside this shop", "Yeh page sirf dukaan ke products, customers aur sales ke sawalon ka jawab deta hai.", "This page only answers questions about the products, customers and sales of the shop."),
    "out_of_stock": (False, "Out of stock", "{match} abhi stock mein nahi hai.", "{match} is currently out of stock."),
    "never_sold": (False, "No sales yet", "{match} abhi tak bika nahi hai.", "{match} has not been sold yet."),
    "listed_as": (False, "Listed under another name", "Hamari dukaan mein {said} ka naam {match} hai.", "In this shop {said} is listed as {match}."),
    "part_period": (False, "Part of the period has no records", "Sales records sirf {first} se {last} tak mojood hain.", "The question covers {period}, but sales records exist only from {first} to {last}."),
    "failed": (True, "Unable to retrieve the information", "Maloomat hasil nahi ho sakin.", "Unable to retrieve the information."),
    "no_rows": (False, "No matching records", "Is sawal ke liye koi record nahi mila.", "No matching records were found."),
    "service": (True, "Service temporarily unavailable", "Service filhal dastiyab nahi hai. Thori dair baad dobara koshish karein.", "Service temporarily unavailable. Please try again in a moment."),
}


def finding(kind, detail="", **values):
    """One finding in the words of the page: whether it stops the answer, a title, a line in Roman Urdu and one in English."""
    stops, title, urdu, english = MESSAGES[kind]
    return {"kind": kind, "stops": stops, "title": title, "urdu": urdu.format(**values), "english": english.format(**values), "detail": detail}


def shop_records(path):
    """The records a question is checked against: products with stock and units sold, months with sales, cities and payment methods."""
    return {name: run_query(path, sql)["rows"] for name, sql in RECORDS.items()}


def catalogue(records):
    """What the shop holds, as lines for the sidebar of the page and for the reader."""
    first, last, count = records["days"][0]
    shelves = {}
    for name, category, *_ in records["products"]:
        shelves.setdefault(category, []).append(name)
    return {
        "Sales": [f"{first} to {last} ({count} sales)"],
        "Products": [f"{category}: {', '.join(names)}" for category, names in shelves.items()],
        "Cities": [", ".join(city for (city,) in records["cities"])],
        "Payment methods": [", ".join(method for (method,) in records["payments"])],
    }


def read_question(client, question, records, today):
    """Ask the reader how a question reads. Returns its reading, or None when it sent none, and the log entry of the request."""
    shelves = "\n".join(f"{title}: {'; '.join(lines)}" for title, lines in catalogue(records).items())
    content = f"<today>{today}</today>\n<catalogue>\n{shelves}\n</catalogue>\n<question>\n{question}\n</question>"
    response, entry = ask(client, [{"role": "user", "content": content}], request=READER_REQUEST)
    call = tool_call(response)
    return (dict(call.input) if call and call.name == READER_TOOL["name"] else None), entry


def same_name(said, name):
    """True when the words of the visitor are a name of the shop, give or take case, order, spaces and a word ending."""
    mine, theirs = (re.findall(r"[a-z0-9]+", text.casefold()) for text in (said, name))

    def known(word, entry):
        # A plural s or an Urdu ending is no spelling mistake: shirt, shirts and shirton are one word, and so are kurta, kurte and kurton
        stem = entry.rstrip("s")
        return len(word) >= len(stem) and word.startswith(stem[:-1] if stem.endswith("a") else stem)

    pairs = [[known(word, entry) for entry in theirs] for word in mine]
    return "".join(mine) == "".join(theirs) or all(any(row) for row in pairs) or all(any(column) for column in zip(*pairs))


def check_reading(reading, records):
    """Check a reading against the records. Returns the findings, and what was checked against the database."""
    if reading["kind"] != "question":
        return [finding("read_only" if reading["kind"] == "change" else "off_topic")], []
    products = {name: (stock, sold) for name, _, stock, sold in records["products"]}
    categories = sorted({category for _, category, *_ in records["products"]})
    cities, payments = ([value for (value,) in records[name]] for name in ("cities", "payments"))
    # Per kind of name: the finding when the shop holds nothing of it, the list shown with it, the stored values and what the page calls the check
    kinds = {
        "product": ("not_found", "Available categories", categories, [*categories, *products], "product availability"),
        "city": ("no_city", "Cities", cities, cities, "cities"),
        "payment": ("no_payment", "Payment methods", payments, payments, "payment methods"),
    }
    found, checked = [], []
    for item in reading["names"]:
        missing, title, shown, stored, label = kinds[item["kind"]]
        said = " ".join(item["said"].split())
        # A catalogue entry counts only when the database holds it
        match = next((entry for entry in stored if entry.casefold() == item["match"].strip().casefold()), None)
        if match is None:
            found.append(finding(missing, f"{title}:\n" + "\n".join(f"- {entry}" for entry in shown), said=said))
        elif not same_name(said, match):
            # Another spelling of the name stops the answer. Another word for it, such as an Urdu one, is only noted
            alike = max(difflib.SequenceMatcher(None, said.casefold(), part.casefold()).ratio() for part in (match, *match.split())) >= CLOSE
            found.append(finding("did_you_mean" if alike else "listed_as", "Type the question again with this name." if alike else "", said=said, match=match))
        if match in products:
            stock, sold = products[match]
            found += [finding(kind, match=match) for kind, holds in (("out_of_stock", stock == 0), ("never_sold", sold == 0)) if holds]
        if label not in checked:
            checked.append(label)

    first, last = reading["first_month"], reading["last_month"] or reading["first_month"]
    if MONTH.fullmatch(first) and MONTH.fullmatch(last) and first <= last:
        day_one, day_last, _ = records["days"][0]
        with_sales = [month for (month,) in records["months"] if first <= month <= last]

        def named(month):
            return f"{calendar.month_name[int(month[5:])]} {month[:4]}"

        period = named(first) if first == last else f"{named(first)} to {named(last)}"
        # Months between the first and the last one, counted to see whether every one of them has a sale
        asked = (int(last[:4]) - int(first[:4])) * 12 + int(last[5:]) - int(first[5:]) + 1
        if not with_sales:
            found.append(finding("no_sales", f"Sales records exist from {day_one} to {day_last}.", period=period))
        elif len(with_sales) < asked:
            found.append(finding("part_period", period=period, first=day_one, last=day_last))
        checked.append("sales period")
    if reading["unclear"].strip():
        found.append(finding("clarify", reading["unclear"].strip()))
    return found, checked


def explain_result(result):
    """The finding for a statement that failed or found nothing. None for a result with values in it."""
    status, rows = result["status"], result["rows"]
    if status == "blocked":
        return finding("read_only")
    if status not in ("ok", "empty"):
        return finding("failed", result["error"])
    # One cell without a value is what an aggregate returns when no row matches
    if not rows or (len(rows) == 1 and len(rows[0]) == 1 and rows[0][0] is None):
        return finding("no_rows", "The sidebar lists what the shop holds.")
    return None
