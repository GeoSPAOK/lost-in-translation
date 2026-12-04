"""Spec 01: pick the 200 test and 20 pilot questions from the Spider dev set."""

import json
import random

import pandas as pd

from text2sql.config import BENCHMARK_DIR, LEVELS, PILOT_PER_LEVEL, RAW_DIR, SEED, SPIDER_SHA256, SPIDER_URL, TEST_PER_LEVEL
from text2sql.db import run_query
from text2sql.spider import database_path, download_spider, load_dev

QUESTION_COLUMNS = ["qid", "dev_index", "db_id", "difficulty", "question", "gold_sql", "gold_rows"]


def build_pool(raw_dir=RAW_DIR):
    """Load the dev questions and run each gold query once on its database."""
    pool = load_dev(raw_dir)
    # The gold check must not depend on machine speed, so the time limit and row cap are off
    queries = zip(pool["db_id"], pool["gold_sql"])
    results = [run_query(database_path(db, raw_dir), sql, timeout=None, max_rows=None) for db, sql in queries]
    pool["gold_rows"] = pd.array([None if result["error"] else len(result["rows"]) for result in results], dtype="Int64")
    pool["gold_error"] = [result["error"] for result in results]
    return pool


def select_questions(pool, seed=SEED, test_per_level=TEST_PER_LEVEL, pilot_per_level=PILOT_PER_LEVEL):
    """Give every dev question a role: test, pilot, unused, duplicate or ineligible."""
    pool = pool.sort_values("dev_index").reset_index(drop=True)
    rng = random.Random(seed)
    order = list(range(len(pool)))
    rng.shuffle(order)

    seen, taken, roles = set(), dict.fromkeys(LEVELS, 0), {}
    for position in order:
        row = pool.iloc[position]
        key = (row["db_id"], " ".join(row["gold_sql"].lower().split()).rstrip("; "))
        if row["gold_error"]:
            roles[position] = "ineligible"
        elif key in seen:
            roles[position] = "duplicate"
        else:
            seen.add(key)
            taken[row["difficulty"]] += 1
            rank = taken[row["difficulty"]]
            roles[position] = "test" if rank <= test_per_level else "pilot" if rank <= test_per_level + pilot_per_level else "unused"

    short = [level for level in LEVELS if taken[level] < test_per_level + pilot_per_level]
    if short:
        raise ValueError(f"Not enough eligible questions for: {', '.join(short)}")

    pool["draw_order"] = pd.Series({position: rank for rank, position in enumerate(order, start=1)})
    pool["role"] = pd.Series(roles)
    pool["qid"] = ""
    for role, prefix, width in (("test", "T", 3), ("pilot", "P", 2)):
        picked = [position for position in order if roles[position] == role]
        # Draw order fills large levels first, so the run order gets its own shuffle
        rng.shuffle(picked)
        pool.loc[picked, "qid"] = [f"{prefix}{number:0{width}d}" for number in range(1, len(picked) + 1)]
    return pool


def benchmark_tables(selected):
    """Map each benchmark file name to its table: the full pool, the test set and the pilot set."""
    tables = {"spider_dev_pool.csv": selected}
    for role in ("test", "pilot"):
        rows = selected[selected["role"] == role].sort_values("qid")
        tables[f"{role}_en.csv"] = rows[QUESTION_COLUMNS].reset_index(drop=True)
    return tables


def main():
    """Rebuild the benchmark files of spec 01 and print a short summary."""
    download_spider()
    selected = select_questions(build_pool())
    BENCHMARK_DIR.mkdir(parents=True, exist_ok=True)
    for name, table in benchmark_tables(selected).items():
        table.to_csv(BENCHMARK_DIR / name, index=False, lineterminator="\n", encoding="utf-8")

    manifest = {
        "spec": "specs/01_data_selection.md",
        "source": {"dataset": "Spider 1.0 dev set", "url": SPIDER_URL, "sha256": SPIDER_SHA256, "license": "CC BY-SA 4.0"},
        "seed": SEED,
        "per_level": {"test": TEST_PER_LEVEL, "pilot": PILOT_PER_LEVEL},
        "difficulty_counts": selected["difficulty"].value_counts().reindex(LEVELS).to_dict(),
        "role_counts": selected["role"].value_counts().sort_index().to_dict(),
    }
    manifest_text = json.dumps(manifest, indent=2) + "\n"
    (BENCHMARK_DIR / "selection_manifest.json").write_text(manifest_text, encoding="utf-8", newline="\n")
    print(selected.groupby(["difficulty", "role"]).size().unstack(fill_value=0).reindex(LEVELS))


if __name__ == "__main__":
    main()
