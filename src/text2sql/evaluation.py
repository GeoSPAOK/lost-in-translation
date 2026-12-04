"""Spec 05: scoring the run logs against the gold results, and the paired tests."""

import argparse
from collections import Counter
from itertools import combinations

import pandas as pd
from scipy.stats import binomtest

from text2sql.agent import read_runs, run_cost
from text2sql.config import BENCHMARK_DIR, LANGUAGES, MODES, RAW_DIR, RESULTS_DIR, RUNS_DIR
from text2sql.db import run_query
from text2sql.spider import database_path

# Statuses of a statement that ran
RAN = ("ok", "empty")


def same_result(expected, got, ordered=False):
    """Execution match of the Spider evaluation: the same rows, columns in any order, row order only if asked."""
    expected, got = [tuple(row) for row in expected], [tuple(row) for row in got]
    if not expected and not got:
        return True
    if len(expected) != len(got) or len(expected[0]) != len(got[0]):
        return False
    shape = list if ordered else Counter
    columns = [shape(column) for column in zip(*got)]
    # A gold column can only pair with an answer column that holds the same values
    options = [[index for index, column in enumerate(columns) if column == shape(wanted)] for wanted in zip(*expected)]

    def orders(chosen=()):
        """Every way to give each gold column its own answer column."""
        if len(chosen) == len(options):
            yield chosen
            return
        for index in options[len(chosen)]:
            if index not in chosen:
                yield from orders((*chosen, index))

    return any(shape(tuple(row[index] for index in order) for row in got) == shape(expected) for order in orders())


def score_runs(split, name=None, benchmark_dir=BENCHMARK_DIR, runs_dir=RUNS_DIR, raw_dir=RAW_DIR):
    """Score every run of a log against the gold results. Returns one row per run."""
    gold = pd.read_csv(benchmark_dir / f"{split}_en.csv").set_index("qid")["gold_sql"]
    results = {}

    def execute(db_id, sql):
        """Run a statement once per database, many runs send the same text."""
        if (db_id, sql) not in results:
            results[db_id, sql] = run_query(database_path(db_id, raw_dir), sql)
        return results[db_id, sql]

    rows = []
    for record in read_runs(name or split, runs_dir):
        expected = execute(record["db_id"], gold[record["qid"]])
        if expected["status"] not in RAN or expected["truncated"]:
            raise ValueError(f"The gold SQL of {record['qid']} did not run: {expected['error'] or 'too many rows'}")
        ordered = "order by" in gold[record["qid"]].lower()
        replays = [execute(record["db_id"], attempt["sql"]) if attempt["sql"] else None for attempt in record["attempts"]]
        right = [got is not None and got["status"] in RAN and not got["truncated"] and same_result(expected["rows"], got["rows"], ordered) for got in replays]
        calls = record["attempts"] + ([record["lesson"]] if record["lesson"] else [])
        rows.append(
            {
                **{field: record[field] for field in ("qid", "language", "mode", "db_id", "difficulty", "status")},
                "attempts": len(record["attempts"]),
                "lessons": len(record["lessons_used"]),
                "valid": record["status"] in RAN,
                "first_correct": right[0],
                "correct": right[-1],
                "gold_empty": expected["status"] == "empty",
                # A statement must run today exactly as it ran in the log
                "replayed": all(got is None or (got["status"], len(got["rows"])) == (attempt["status"], attempt["rows"]) for got, attempt in zip(replays, record["attempts"])),
                "input_tokens": sum(call["input_tokens"] for call in calls),
                "output_tokens": sum(call["output_tokens"] for call in calls),
                "seconds": round(sum(attempt["llm_seconds"] + attempt["sql_seconds"] for attempt in record["attempts"]), 2),
                "cost_usd": round(run_cost(record), 6),
            }
        )
    return pd.DataFrame(rows)


def accuracy(scores, by, column="correct"):
    """Share of right answers per group, with a 95 percent Wilson interval."""

    def one(group):
        right, runs = int(group[column].sum()), len(group)
        low, high = binomtest(right, runs).proportion_ci(method="wilson")
        return pd.Series({"runs": runs, "right": right, "accuracy": right / runs, "low": low, "high": high})

    return scores.groupby(by, sort=False).apply(one).astype({"runs": int, "right": int})


def paired_test(first, second):
    """McNemar's exact test on two paired columns: only the pairs that differ count."""
    higher, lower = int((first > second).sum()), int((first < second).sum())
    p = binomtest(higher, higher + lower).pvalue if higher + lower else 1.0
    return {"first higher": higher, "second higher": lower, "p": float(p)}


def comparisons(scores, column="correct"):
    """The planned paired tests: language gap per mode, gain between modes, and change of the gap."""
    wide = scores.pivot(index="qid", columns=["language", "mode"], values=column).astype(int)
    gap = {mode: wide["en", mode] - wide["ur", mode] for mode in MODES}
    pairs = [("language gap", f"{mode}: English minus Roman Urdu", wide["en", mode], wide["ur", mode]) for mode in MODES]
    pairs += [("mode gain", f"{LANGUAGES[language]}: {later} minus {earlier}", wide[language, later], wide[language, earlier]) for language in LANGUAGES for earlier, later in combinations(MODES, 2)]
    pairs += [("gap change", f"gap in single minus gap in {mode}", gap["single"], gap[mode]) for mode in list(MODES)[1:]]

    table = pd.DataFrame([{"kind": kind, "comparison": label, "difference": first.mean() - second.mean(), **paired_test(first, second)} for kind, label, first, second in pairs])
    # Holm correction: the smallest p value is multiplied by the number of tests, the next by one less
    ranked = table["p"].sort_values()
    table["p_holm"] = (ranked * list(range(len(ranked), 0, -1))).cummax().clip(upper=1)
    return table


def main():
    parser = argparse.ArgumentParser(description="Score a run log against the gold results. Calls no API.")
    parser.add_argument("split", choices=["pilot", "test"])
    parser.add_argument("--name", help="folder under data/runs, default is the split name")
    options = parser.parse_args()
    name = options.name or options.split
    scores = score_runs(options.split, name)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / f"{name}_scores.csv"
    scores.to_csv(path, index=False, lineterminator="\n")
    print(accuracy(scores, ["language", "mode"]).round(3).to_string())
    print(f"Scores: {path} | runs: {len(scores)} | right: {int(scores['correct'].sum())}")


if __name__ == "__main__":
    main()
