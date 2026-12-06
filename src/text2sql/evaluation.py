"""Specs 05, 06 and 11: scoring the run logs against the gold results, and the paired tests."""

import argparse
from collections import Counter
from itertools import combinations

import pandas as pd
from scipy.stats import binomtest

from text2sql.agent import read_runs, run_cost, run_requests, tidy
from text2sql.config import BENCHMARK_DIR, CHECKED_MODES, LANGUAGES, MODES, RAW_DIR, REPLAY_TIMEOUT_S, RESULTS_DIR, RUNS_DIR, VERIFIER_MODES
from text2sql.db import RAN, run_query
from text2sql.spider import database_path

# The twelve planned tests of spec 06, passed to comparisons with the scores of both experiments
VERIFIER_TESTS = {
    "gaps": ("verified", "verified_reflexion"),
    "gains": (("single", "verified"), ("correction", "verified"), ("verified", "verified_reflexion"), ("reflexion", "verified_reflexion")),
    "changes": ("verified", "verified_reflexion"),
}
# The twelve planned tests of spec 11, the same questions asked of the checked modes
CHECKED_TESTS = {
    "gaps": ("checked", "checked_reflexion"),
    "gains": (("single", "checked"), ("correction", "checked"), ("checked", "checked_reflexion"), ("reflexion", "checked_reflexion")),
    "changes": ("checked", "checked_reflexion"),
}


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
            results[db_id, sql] = run_query(database_path(db_id, raw_dir), sql, timeout=REPLAY_TIMEOUT_S)
        return results[db_id, sql]

    rows = []
    for record in read_runs(name or split, runs_dir):
        expected = execute(record["db_id"], gold[record["qid"]])
        if expected["status"] not in RAN or expected["truncated"]:
            raise ValueError(f"The gold SQL of {record['qid']} did not run: {expected['error'] or 'too many rows'}")
        ordered = "order by" in gold[record["qid"]].lower()
        replays = [execute(record["db_id"], attempt["sql"]) if attempt["sql"] else None for attempt in record["attempts"]]
        right = [got is not None and got["status"] in RAN and not got["truncated"] and same_result(expected["rows"], got["rows"], ordered) for got in replays]
        calls = run_requests(record)
        reviews = [attempt["review"] for attempt in record["attempts"] if attempt.get("review")]
        row = {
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
            # Time until the final answer: the attempts and the verdicts, without the lesson that follows
            "seconds": round(sum(attempt["llm_seconds"] + attempt["sql_seconds"] for attempt in record["attempts"]) + sum(review["llm_seconds"] for review in reviews), 2),
            "cost_usd": round(run_cost(record), 6),
        }
        # Whether the run ended with the generator sending its last statement again
        last = record["attempts"][-2:]
        kept = len(last) == 2 and all(attempt["status"] in RAN for attempt in last) and tidy(last[0]["sql"]) == tidy(last[1]["sql"])
        if record["mode"] in VERIFIER_MODES:
            # Spec 06: what the verifier said about the first statement
            row |= {"reviews": len(reviews), "first_verdict": (record["attempts"][0].get("review") or {}).get("verdict") or "none", "kept": kept}
        if record["mode"] in CHECKED_MODES:
            # Spec 11: what the checks of Python found
            found = [attempt.get("checks") for attempt in record["attempts"]]
            first = "none" if found[0] is None else "finding" if found[0]["problems"] else "clean"
            row |= {"checks": sum(bool(one and one["problems"]) for one in found), "first_check": first, "kept": kept}
        rows.append(row)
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


def comparisons(scores, column="correct", gaps=tuple(MODES), gains=tuple(combinations(MODES, 2)), changes=tuple(MODES)[1:]):
    """The planned paired tests: language gap in a mode, gain between two modes, and change of the gap against single."""
    wide = scores.pivot(index="qid", columns=["language", "mode"], values=column).astype(int)
    gap = {mode: wide["en", mode] - wide["ur", mode] for mode in ("single", *changes)}
    pairs = [("language gap", f"{mode}: English minus Roman Urdu", wide["en", mode], wide["ur", mode]) for mode in gaps]
    pairs += [("mode gain", f"{LANGUAGES[language]}: {later} minus {earlier}", wide[language, later], wide[language, earlier]) for language in LANGUAGES for earlier, later in gains]
    pairs += [("gap change", f"gap in single minus gap in {mode}", gap["single"], gap[mode]) for mode in changes]

    table = pd.DataFrame([{"kind": kind, "comparison": label, "difference": first.mean() - second.mean(), **paired_test(first, second)} for kind, label, first, second in pairs])
    # Holm correction: the smallest p value is multiplied by the number of tests, the next by one less
    ranked = table["p"].sort_values()
    table["p_holm"] = (ranked * list(range(len(ranked), 0, -1))).cummax().clip(upper=1)
    return table


def main():
    parser = argparse.ArgumentParser(description="Score a run log against the gold results. Calls no API.")
    parser.add_argument("split", choices=["pilot", "test", "variants"])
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
