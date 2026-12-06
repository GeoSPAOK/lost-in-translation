"""Spec 07: the replay check. First statements logged by a verifier run are judged once more by another verifier model."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pandas as pd

from text2sql.agent import PROMPT_ID, VERIFIER_REQUEST, make_client, read_runs, verifier_id, verify
from text2sql.config import LANGUAGES, PRICES, RAW_DIR, RESULTS_DIR, RUNS_DIR, SEED
from text2sql.db import run_query, schema_text
from text2sql.spider import database_path


def replay(model, name, source="test_verified", budget=3.0, workers=6, client=None, runs_dir=RUNS_DIR, results_dir=RESULTS_DIR, raw_dir=RAW_DIR):
    """Ask another verifier model about logged first statements. Appends to its own log and writes a table. Safe to stop and rerun."""
    if model not in PRICES:
        raise SystemExit(f"The model '{model}' has no list price in config.PRICES, so its cost could not be tracked.")
    request = {**VERIFIER_REQUEST, "model": model}
    stamp, (price_in, price_out) = f"{PROMPT_ID}+{verifier_id(request)}", PRICES[model]
    # The sample: every wrong first statement that got a verdict, and per language as many right ones, drawn with the fixed seed
    scores = pd.read_csv(results_dir / f"{source}_scores.csv")
    judged = scores[scores["first_verdict"] != "none"]
    wrong, right = judged[~judged["first_correct"]], judged[judged["first_correct"]]
    drawn = [right[right["language"] == language].sample(n=min(int((wrong["language"] == language).sum()), int((right["language"] == language).sum())), random_state=SEED) for language in LANGUAGES]
    picked = pd.concat([wrong, *drawn]).sort_index()

    log_path = runs_dir / name / "verdicts.jsonl"
    lines = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()] if log_path.exists() else []
    if any(line["prompt"] != stamp or line["source"] != source for line in lines):
        raise SystemExit(f"The log '{name}' was made with another verifier or from another run log. Pick a new --name.")
    runs = {(run["qid"], run["language"], run["mode"]): run for run in read_runs(source, runs_dir)}
    done = {(line["qid"], line["language"], line["mode"]) for line in lines}
    todo = [key for key in zip(picked["qid"], picked["language"], picked["mode"]) if key not in done]
    spent = sum(line["input_tokens"] * price_in + line["output_tokens"] * price_out for line in lines) / 1_000_000
    client = client or (make_client() if todo else None)

    def judge(key):
        # The message is the one the first verifier got for this statement: schema, question, statement and result
        run = runs[key]
        path, sql = database_path(run["db_id"], raw_dir), run["attempts"][0]["sql"]
        review = verify(client, schema_text(path), run["question"], sql, run_query(path, sql), request=request)
        about = {"qid": key[0], "language": key[1], "mode": key[2], "source": source, "sql": sql, "prompt": stamp}
        return {**about, "started": datetime.now(timezone.utc).isoformat(timespec="seconds"), **review}

    log_path.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(workers) as pool, open(log_path, "a", encoding="utf-8", newline="\n") as log:
        for start in range(0, len(todo), workers):
            if spent >= budget:
                print(f"Stopped with {len(todo) - start} statements left: the log has cost {spent:.2f} USD and the budget is {budget:.2f} USD. Raise --budget to go on.")
                break
            for line in pool.map(judge, todo[start : start + workers]):
                log.write(json.dumps(line, ensure_ascii=False) + "\n")
                log.flush()
                lines.append(line)
                spent += (line["input_tokens"] * price_in + line["output_tokens"] * price_out) / 1_000_000

    # The table: each new verdict next to the logged verdict of the source run and the gold match of the statement
    new = {(line["qid"], line["language"], line["mode"]): line for line in lines}
    table = picked[["qid", "language", "mode", "db_id", "difficulty", "first_correct"]]
    table = table[[key in new for key in zip(table["qid"], table["language"], table["mode"])]].copy()
    keys = list(zip(table["qid"], table["language"], table["mode"]))
    table["source_verdict"] = [runs[key]["attempts"][0]["review"]["verdict"] for key in keys]
    table["verdict"] = [new[key]["verdict"] for key in keys]
    table["problem"] = [new[key]["problem"] for key in keys]
    results_dir.mkdir(parents=True, exist_ok=True)
    table.to_csv(results_dir / f"{name}_verdicts.csv", index=False, lineterminator="\n")
    print(f"Log: {log_path} | verdicts: {len(lines)} of {len(picked)} | cost: {spent:.2f} USD")
    return table


def main():
    parser = argparse.ArgumentParser(description="Replay check of spec 07: another verifier model judges logged first statements.")
    parser.add_argument("model", help="model of the verifier, for example claude-opus-5-5")
    parser.add_argument("--name", required=True, help="folder under data/runs for the new verdicts")
    parser.add_argument("--source", default="test_verified", help="verifier run log whose first statements are judged again")
    parser.add_argument("--budget", type=float, default=3.0, help="stop once the log has cost this many USD")
    parser.add_argument("--workers", type=int, default=6, help="requests sent side by side")
    table = replay(**vars(parser.parse_args()))
    kind = table["first_correct"].map({True: "right statements", False: "wrong statements"})
    counts = {"judged": kind.value_counts(), "rejected in the source run": kind[table["source_verdict"] == "reject"].value_counts(), "rejected in the replay": kind[table["verdict"] == "reject"].value_counts()}
    print(pd.DataFrame(counts).fillna(0).astype(int))


if __name__ == "__main__":
    main()
