"""Spec 10: the synthetic shop database of the demo, its validation questions and the validation run."""

import argparse
import random
import sqlite3
from contextlib import closing
from datetime import date, timedelta

import pandas as pd

from text2sql.agent import read_runs, run_benchmark
from text2sql.config import DEMO_DIR, RESULTS_DIR, RUNS_DIR, SEED
from text2sql.db import run_query
from text2sql.evaluation import accuracy, score_runs
from text2sql.spider import database_path
from text2sql.translation import CSV_FORMAT, read_sheet, translation_problems

SHOP = "shop"
# The comments stay in the schema the model reads, so it knows the unit of a price and the form of a date
SCHEMA = """
CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price INTEGER NOT NULL, -- price of one unit in rupees
    stock INTEGER NOT NULL -- units in the shop now
);
CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL
);
CREATE TABLE sales (
    sale_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
    sale_date TEXT NOT NULL, -- day of the sale as YYYY-MM-DD
    payment_method TEXT NOT NULL -- Cash, Card or JazzCash
);
CREATE TABLE sale_items (
    sale_id INTEGER NOT NULL REFERENCES sales(sale_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    quantity INTEGER NOT NULL, -- units sold
    unit_price INTEGER NOT NULL -- price of one unit in rupees at the sale
);
"""
PRODUCTS = [
    (1, "White Cotton Shirt", "Shirts", 1800, 42),
    (2, "Blue Denim Shirt", "Shirts", 2500, 18),
    (3, "Check Casual Shirt", "Shirts", 2200, 7),
    (4, "Black Dress Trouser", "Trousers", 2800, 25),
    (5, "Khaki Chino Trouser", "Trousers", 3000, 12),
    (6, "Blue Jeans", "Trousers", 3500, 30),
    (7, "Peshawari Chappal", "Shoes", 4500, 9),
    (8, "Black Formal Shoes", "Shoes", 6500, 14),
    (9, "White Sneakers", "Shoes", 5500, 4),
    (10, "Leather Belt", "Accessories", 1200, 35),
    (11, "Wool Cap", "Accessories", 600, 0),
    (12, "Cotton Socks Pack", "Accessories", 450, 60),
    (13, "White Shalwar Kameez", "Traditional", 4200, 16),
    (14, "Embroidered Kurta", "Traditional", 3800, 22),
]
# The last product is new in the shop and has no sale yet
NEVER_SOLD = 14
CUSTOMERS = [
    (1, "Ahmed Khan", "Lahore"),
    (2, "Fatima Malik", "Karachi"),
    (3, "Bilal Hussain", "Lahore"),
    (4, "Ayesha Siddiqui", "Islamabad"),
    (5, "Usman Tariq", "Karachi"),
    (6, "Zainab Raza", "Faisalabad"),
    (7, "Hamza Sheikh", "Lahore"),
    (8, "Maryam Iqbal", "Islamabad"),
    (9, "Ali Raza", "Karachi"),
    (10, "Sana Javed", "Faisalabad"),
    (11, "Imran Qureshi", "Lahore"),
    (12, "Hira Butt", "Islamabad"),
]
# Some customers come more often than others
VISITS = (5, 4, 4, 3, 3, 2, 2, 2, 1, 1, 1, 1)
PAYMENTS = {"Cash": 60, "Card": 25, "JazzCash": 15}
SALES, FIRST_DAY, DAYS = 150, date(2026, 1, 1), 181
QUESTION_FILE = "shop_questions.csv"


def build_shop(path, seed=SEED):
    """Create the synthetic shop database. The same seed always gives the same rows."""
    rng = random.Random(seed)
    sold = [product for product in PRODUCTS if product[0] != NEVER_SOLD]
    sales, items = [], []
    for sale_id, day in enumerate(sorted(rng.randrange(DAYS) for _ in range(SALES)), start=1):
        customer = rng.choices(CUSTOMERS, weights=VISITS)[0]
        sales.append((sale_id, customer[0], (FIRST_DAY + timedelta(days=day)).isoformat(), rng.choices(list(PAYMENTS), weights=list(PAYMENTS.values()))[0]))
        items += [(sale_id, product[0], rng.randint(1, 3), product[3]) for product in rng.sample(sold, rng.randint(1, 3))]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    # Building is the only write. Every query of the agent, the scoring and the app goes through the read-only run_query
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(SCHEMA)
        for table, rows in (("products", PRODUCTS), ("customers", CUSTOMERS), ("sales", sales), ("sale_items", items)):
            connection.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * len(rows[0]))})", rows)
        connection.commit()
    return path


def shop_questions(demo_dir=DEMO_DIR):
    """The validation questions as read, with the problems of each row. The gold SQL must run and return rows."""
    table = read_sheet(demo_dir / QUESTION_FILE)
    table = table.apply(lambda column: column.str.strip())
    table["reviewed"] = table["reviewed"].str.lower() == "yes"
    path = database_path(SHOP, demo_dir)
    ran = [run_query(path, sql)["status"] == "ok" for sql in table["gold_sql"]]
    worded = [translation_problems(english, urdu) for english, urdu in zip(table["question_en"], table["question_ur"])]
    table["problems"] = [", ".join([*problems, *([] if ok else ["gold SQL returns no rows or fails"])]) for problems, ok in zip(worded, ran)]
    return table


def main(demo_dir=DEMO_DIR, runs_dir=RUNS_DIR, results_dir=RESULTS_DIR, run=False, **options):
    """Do the next step that is possible: the database, the question files, the paid validation runs if asked, the scores."""
    path = database_path(SHOP, demo_dir)
    if not path.exists():
        build_shop(path)
        print(f"Built {path}.")
    table = shop_questions(demo_dir)
    print(f"Shop questions: {table['reviewed'].sum()} of {len(table)} rows marked yes.")
    failing = table.loc[table["problems"] != "", ["qid", "problems"]]
    if len(failing):
        print("Rows that fail the automatic checks:", failing.to_string(index=False), sep="\n")
    if len(failing) or not table["reviewed"].all():
        print(f"Next: finish {QUESTION_FILE}, then run this command again.")
        return

    # One split named shop: the English rows carry the gold SQL, the Roman Urdu rows are asked
    for language in ("en", "ur"):
        table.assign(db_id=SHOP, question=table[f"question_{language}"])[["qid", "db_id", "difficulty", "question", "gold_sql"]].to_csv(demo_dir / f"shop_{language}.csv", **CSV_FORMAT)
    if run:
        run_benchmark(SHOP, languages=("ur",), benchmark_dir=demo_dir, raw_dir=demo_dir, runs_dir=runs_dir, **options)
    if not read_runs(SHOP, runs_dir):
        print("Next: python -m text2sql.shop --run asks the questions in all three modes. It calls the paid API.")
        return
    scores = score_runs(SHOP, benchmark_dir=demo_dir, runs_dir=runs_dir, raw_dir=demo_dir)
    scores.to_csv(results_dir / "shop_scores.csv", index=False, lineterminator="\n")
    print(accuracy(scores, ["language", "mode"]).round(3).to_string())
    print(f"Scores: shop_scores.csv | runs: {len(scores)} | right: {int(scores['correct'].sum())}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Demo of spec 10: build the shop database, check its questions, and validate when asked.")
    parser.add_argument("--run", action="store_true", help="ask the validation questions in all three modes, this calls the paid API")
    parser.add_argument("--budget", type=float, default=1.0, help="stop once the log has cost this many USD")
    main(**vars(parser.parse_args()))
