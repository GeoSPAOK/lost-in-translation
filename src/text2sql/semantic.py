"""Spec 12: semantic evaluation. Judges outside the agent decide whether a result answers the question, next to the gold match of spec 05."""

import argparse
import hashlib
import json
import random
import sys
import time
from datetime import datetime, timezone

import anthropic
import pandas as pd

from text2sql.agent import make_client, read_runs, tidy
from text2sql.config import ANALYSIS_DIR, BENCHMARK_DIR, EFFORT, MAX_TOKENS, MODES, RAW_DIR, REPLAY_TIMEOUT_S, RESULTS_DIR, RUNS_DIR, SEED
from text2sql.db import RAN, result_text, run_query, schema_text
from text2sql.evaluation import VERIFIER_TESTS, comparisons, same_result
from text2sql.spider import database_path
from text2sql.translation import CSV_FORMAT, read_sheet

VERDICTS = ("correct", "incorrect", "uncertain")
JUDGES = ("judge1", "judge2")
# Every judge is this model, which is not the model that wrote the SQL: Claude Code agents, and the API for the rest of the test set
JUDGE_MODEL = "claude-fable-5-2"
# The scored logs whose final answers are judged, per split
SEMANTIC_LOGS = {"pilot": ("pilot", "pilot_verified", "pilot_verified_opus", "pilot_checked"), "test": ("test", "test_verified")}
# Statements shown per candidate, rows shown of its result, and rows shown of an evidence query
SHOWN_STATEMENTS, SHOWN_RESULT_ROWS, SHOWN_EVIDENCE_ROWS = 3, 10, 5
# The three columns that hold the validation of the owner
OWNER = ["owner_verdict", "reviewed", "note"]
# Results drawn at random for the owner to validate first
VALIDATION_SAMPLE = 40

BRIEF = """\
# Brief for the judges

You judge answers to questions about a SQLite database. The task is to say whether a result is a true answer to the question. It is not to say whether it equals a reference answer.

For each question you receive the schema, the question and one or more candidates. A candidate is a result, shown with SQL statements that returned it. The candidates come from different sources. You are not told which, and it must not matter.

## How to judge

1. Read the question and write down every reasonable reading of it. Most questions have one. A reading is reasonable when a careful person could mean it.
2. Look at the data yourself with read-only queries. Check what the verdict depends on: how a value is stored, whether rows tie, repeat or hold NULL, and what the full result of a statement is.
3. Give each candidate a verdict by the rules below. Judge it by the question and the data, never by the other candidates and never by how its SQL is written.

## Rules

- Rows. A candidate is correct when its rows are exactly what a reasonable reading asks for: none missing and none extra.
- Columns. The result must hold every item the question asks for. A missing item makes it incorrect. A further column does not, as long as the asked items are there. Where the question asks for things without naming a column, a name and an id are both acceptable.
- Order. The order of rows counts only when the question asks for an order.
- Repeats. Repeated rows count when they change the meaning, as in a count, a sum or a list of different things. Where the question asks for a list and does not say whether repeats are wanted, a list with repeats and a list without are both acceptable.
- Stored form. A name or a value in the question means the thing in the database, however the database stores it: in another letter case or with spaces around it. A candidate that finds nothing only because it compares with the text exactly as the question writes it has not answered the question.
- Ties. When the question asks for the one top or bottom thing and several rows tie for it, one of the tied rows and all of them are both acceptable.
- No rows. An empty result is correct when the database really holds nothing that the question asks for. Confirm that with a query of your own.
- Uncertain. When the question and the data do not let you decide, the verdict is uncertain. Say what is missing. Do not guess.

## Verdicts

- correct: the result is a true answer under a reasonable reading.
- incorrect: the result is a true answer under no reasonable reading.
- uncertain: you cannot decide.

Mark the question as ambiguous when two reasonable readings give different results on this database.

## Evidence

Every verdict needs at least one SQL query that you ran and that supports it. A program runs your queries again and stores what they return, so write queries that show the point on their own.

## Output

Write one JSON file per question, named after its qid, with exactly these keys:

{
  "qid": "P01",
  "readings": ["each reasonable reading of the question, one sentence each"],
  "ambiguous": false,
  "verdicts": [
    {"id": "P01-1", "verdict": "correct", "reason": "one to three sentences that name the facts", "evidence": ["SELECT ..."]}
  ]
}

Give one verdict for every candidate of the question, and no other text in the file.
"""
# Fingerprint of the rules a judge follows. Every judgement belongs to one brief
BRIEF_ID = hashlib.sha256(BRIEF.encode()).hexdigest()[:12]
# The working steps and limits of an agent. They hold no judging rule, so they are not part of the fingerprint
TASK = """\
# Task for a judge

You are a judge in a research evaluation of answers to database questions. Work carefully: your verdicts are stored as research data.

Your launch message names the split, your judge name and your questions. The folder of the split is `data/analysis/semantic/<split>/` in the project.

1. Read `brief.md` in that folder. It holds the rules and the exact output format. Follow it to the letter.
2. Judge your questions. Each has one packet, `packets/<qid>.json`, with the schema, the question and the candidates.
3. Look at the data yourself. The only way to query a database is the command `python -m text2sql.semantic query <db_id>`, with the database id of the packet and the SQL on standard input. It is read-only and shows at most 30 rows, so use count(*) for sizes. You may run a candidate's own statement to see its full result. Run several queries per question: check how values are stored (spaces, letter case), ties, repeated rows and NULLs wherever a verdict depends on them.
4. For each question write one JSON file, in the format of the brief, to `<your judge name>/<qid>.json` in the folder of the split. Give one verdict for every candidate of the question. Every verdict needs a reason and at least one SQL query in "evidence" that you really ran and that shows the point on its own. The evidence entries are plain SQL strings. A program runs them again.

Hard limits. They protect the evaluation.

- Open no other file of the project: not the benchmark files, logs, results, specs, notebooks, source code or the folder of another judge. They would tell you where a candidate comes from or what someone else decided, and you must not know that.
- Do not try to find out which candidate is a reference answer, and do not let the style of a statement influence you.
- Change no file except your own output files. No git commands, no network, no API calls.
- Judge every question with the same care. Do not guess: use the verdict uncertain when the question and the data do not let you decide.

When done, report one line per question: the qid, the verdict of each candidate, whether you marked the question as ambiguous, and anything that went wrong.
"""
# Rule 26: the same working steps for a judge that is asked through the API and looks at the data with a tool
API_TASK = """\
# Task for a judge

You are a judge in a research evaluation of answers to database questions. Work carefully: your verdicts are stored as research data.

1. The brief below holds the rules and the exact output format. Follow it to the letter.
2. The message holds the packet of one question: the schema, the question and the candidates.
3. Look at the data yourself with the tool `query`. It is read-only and shows at most 30 rows, so use count(*) for sizes. You may run a candidate's own statement to see its full result. Run several queries: check how values are stored (spaces, letter case), ties, repeated rows and NULLs wherever a verdict depends on them. Send the queries you need together in one response where you can. You have at most five rounds of queries.
4. When you have seen enough, reply with the JSON of the brief and nothing else: no words around it and no code fence. Give one verdict for every candidate of the question. Every verdict needs a reason and at least one SQL query in "evidence" that you really ran with the tool and that shows the point on its own. The evidence entries are plain SQL strings. A program runs them again.

Limits. They protect the evaluation.

- Do not try to find out which candidate is a reference answer, and do not let the style of a statement influence you.
- Judge with care. Do not guess: use the verdict uncertain when the question and the data do not let you decide.
"""
QUERY_TOOL = {
    "name": "query",
    "description": "Run one read-only SQL statement on the SQLite database of the question and get its result. At most 30 rows are shown. Writes and every other kind of statement are refused.",
    "input_schema": {"type": "object", "properties": {"sql": {"type": "string", "description": "One SQLite SELECT statement."}}, "required": ["sql"], "additionalProperties": False},
}
# Everything an API judge is sent beside the packet. The task and the brief are marked for the prompt cache
JUDGE_REQUEST = {
    "model": JUDGE_MODEL,
    "max_tokens": MAX_TOKENS,
    "system": [{"type": "text", "text": API_TASK + "\n" + BRIEF, "cache_control": {"type": "ephemeral"}}],
    "tools": [QUERY_TOOL],
    "thinking": {"type": "adaptive", "display": "summarized"},
    "output_config": {"effort": EFFORT},
}
API_JUDGE_ID = hashlib.sha256(json.dumps(JUDGE_REQUEST).encode()).hexdigest()[:12]
# List price of the judge model in USD per million tokens. A batch costs half, a cache write 1.25 times and a cache read 0.025 times the input price
JUDGE_PRICE, BATCH_SHARE, CACHE_WRITE, CACHE_READ = (8.00, 40.00), 0.5, 1.25, 0.025
# USD kept free per judgement that is started. The dearest judgement of the check on the pilot cost 0.065
JUDGEMENT_RESERVE = 0.09
# Requests one judgement may take: five rounds of queries and the answer
JUDGE_ROUNDS = 6
LAST_ROUND = "This was the last round of queries. Reply now with the JSON of the brief and nothing else."


def candidates(split, logs=None, benchmark_dir=BENCHMARK_DIR, runs_dir=RUNS_DIR, raw_dir=RAW_DIR):
    """Every distinct result per question: the gold SQL and each final statement of the logs, grouped by the rows they return."""
    finals = {}
    for name in logs or SEMANTIC_LOGS[split]:
        for run in read_runs(name, runs_dir):
            finals.setdefault(run["qid"], []).append((tidy(run["sql"]), (name, run["language"], run["mode"])))
    found = []
    for row in pd.read_csv(benchmark_dir / f"{split}_en.csv").itertuples():
        path, sent = database_path(row.db_id, raw_dir), finals.get(row.qid, [])
        texts = list(dict.fromkeys([tidy(row.gold_sql), *sorted(text for text, _ in sent if text)]))
        # Row order separates two results only when a statement of the question sorts its rows
        ordered, groups = any("order by" in text.lower() for text in texts), []
        for text in texts:
            result = run_query(path, text, timeout=REPLAY_TIMEOUT_S)
            # A statement that fails gave no answer, so it is no candidate
            if result["status"] not in RAN:
                continue
            group = next((group for group in groups if same_result(group["result"]["rows"], result["rows"], ordered)), None)
            if group is None:
                groups.append(group := {"result": result, "statements": []})
            group["statements"].append(text)
        # A fixed shuffle, so neither the place nor the letter of a candidate tells where it comes from
        shuffle = random.Random(f"{SEED}:{row.qid}")
        shuffle.shuffle(groups)
        for number, group in enumerate(groups, start=1):
            shuffle.shuffle(group["statements"])
            unit = {"qid": row.qid, "db_id": row.db_id, "question": row.question, "candidate": f"{row.qid}-{number}", "statements": group["statements"]}
            unit |= {"gold": tidy(row.gold_sql) in group["statements"], "rows": len(group["result"]["rows"]), "shown": result_text(group["result"], SHOWN_RESULT_ROWS)}
            found.append(unit | {"runs": [key for text, key in sent if text in group["statements"]]})
    return found


def packets(split, analysis_dir=ANALYSIS_DIR, **folders):
    """Write the blind packets, the brief and the task once. Later calls check that they still match the logs. Returns the candidates."""
    units, folder = candidates(split, **folders), analysis_dir / "semantic" / split
    raw_dir, built = folders.get("raw_dir", RAW_DIR), {}
    for unit in units:
        packet = built.setdefault(unit["qid"], {"qid": unit["qid"], "db_id": unit["db_id"], "question": unit["question"], "schema": schema_text(database_path(unit["db_id"], raw_dir)), "candidates": []})
        # A packet names no source: not the gold SQL, not a mode, a language or a log, and not how many runs gave the result
        shown = {"id": unit["candidate"], "statements": unit["statements"][:SHOWN_STATEMENTS], "more_statements": max(len(unit["statements"]) - SHOWN_STATEMENTS, 0), "result": unit["shown"]}
        packet["candidates"].append(shown)
    files = {folder / "brief.md": BRIEF, folder / "task.md": TASK, **{folder / "packets" / f"{qid}.json": json.dumps(packet, indent=2, ensure_ascii=False) + "\n" for qid, packet in built.items()}}
    for path, text in files.items():
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        elif path.read_text(encoding="utf-8") != text:
            raise ValueError(f"{path.name} no longer matches the logs or the brief. Judgements belong to the stored packets, so keep the logs and the brief as they were.")
    return units


def judgements(split, analysis_dir=ANALYSIS_DIR, **folders):
    """One row per candidate: what each judge said, the evidence run again, the automated verdict and the owner's validation."""
    folder, raw_dir, rows = analysis_dir / "semantic" / split, folders.get("raw_dir", RAW_DIR), []
    for unit in packets(split, analysis_dir, **folders):
        row = {name: unit[name] for name in ("qid", "candidate", "question", "gold", "rows")} | {"runs": len(unit["runs"]), "statements": " ;; ".join(unit["statements"][:SHOWN_STATEMENTS]), "result": unit["shown"].replace("\n", " || ")}
        for judge in JUDGES:
            path = folder / judge / f"{unit['qid']}.json"
            said = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
            mine = [verdict for verdict in said["verdicts"] if verdict["id"] == unit["candidate"]] if said else []
            if said and (len(mine) != 1 or mine[0]["verdict"] not in VERDICTS or not mine[0]["reason"].strip() or not mine[0]["evidence"] or not all(isinstance(sql, str) for sql in mine[0]["evidence"])):
                raise ValueError(f"{judge}/{path.name} needs one verdict for {unit['candidate']}, from {VERDICTS}, with a reason and SQL queries as evidence.")
            # Every evidence query runs again through the read-only tool, so a stored result is never the word of a judge
            replays = [(sql, run_query(database_path(unit["db_id"], raw_dir), sql, timeout=REPLAY_TIMEOUT_S)) for sql in mine[0]["evidence"]] if mine else []
            sound = all(result["status"] in RAN for _, result in replays)
            row |= {
                f"{judge}_verdict": (mine[0]["verdict"] if sound else "uncertain") if mine else "",
                f"{judge}_reason": mine[0]["reason"].strip() if mine else "",
                f"{judge}_evidence": " ## ".join(f"{tidy(sql)} => {result_text(result, SHOWN_EVIDENCE_ROWS)}".replace("\n", " || ") for sql, result in replays),
                f"{judge}_ambiguous": bool(said["ambiguous"]) if said else False,
                f"{judge}_readings": " | ".join(said["readings"]) if said else "",
            }
        given = [row[f"{judge}_verdict"] for judge in JUDGES]
        # Two equal verdicts stand. Two different ones leave the answer uncertain, and a missing judge leaves it open
        row["verdict"] = "" if "" in given else given[0] if len(set(given)) == 1 else "uncertain"
        row["ambiguous"] = all(row[f"{judge}_ambiguous"] for judge in JUDGES)
        rows.append(row)
    table = pd.DataFrame(rows)

    sheet_path = analysis_dir / f"semantic_review_{split}.csv"
    if not sheet_path.exists() and (table["verdict"] != "").all():
        # A fixed random sample marks the rows the owner validates first. It is drawn from the names alone, not from a verdict
        drawn = set(random.Random(f"{SEED}:{split}:sample").sample(list(table["candidate"]), min(VALIDATION_SAMPLE, len(table))))
        marks = ["yes" if candidate in drawn else "" for candidate in table["candidate"]]
        # The sheet holds human work, so it is written once, with empty columns for the owner. The gold SQL is not marked
        table.drop(columns="gold").assign(sample=marks, **dict.fromkeys(OWNER, "")).to_csv(sheet_path, **CSV_FORMAT)
    owner = read_sheet(sheet_path).set_index("candidate") if sheet_path.exists() else pd.DataFrame()
    # The pilot sheet was written before the sample existed, so the column may be missing
    owner = owner.reindex(index=table["candidate"], columns=[*OWNER, "sample"]).astype(object).fillna("").astype(str).apply(lambda column: column.str.strip())
    # A verdict is validated only when the owner gave one of the three words and marked the row
    validated = owner["owner_verdict"].str.lower().isin(VERDICTS) & (owner["reviewed"].str.lower() == "yes")
    table["owner_verdict"], table["note"] = owner["owner_verdict"].str.lower().where(validated, "").to_numpy(), owner["note"].to_numpy()
    return table.assign(sample=(owner["sample"].str.lower() == "yes").to_numpy())


def sound(text, qid, ids):
    """Whether a reply is a judgement in the format of the brief, with one verdict for every candidate."""
    try:
        said = json.loads(text)
        whole = said["qid"] == qid and isinstance(said["ambiguous"], bool) and isinstance(said["readings"], list) and sorted(verdict["id"] for verdict in said["verdicts"]) == sorted(ids)
        return whole and all(verdict["verdict"] in VERDICTS and verdict["reason"].strip() and verdict["evidence"] and all(isinstance(sql, str) for sql in verdict["evidence"]) for verdict in said["verdicts"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def api_judge(split, budget, questions=None, judges=JUDGES, client=None, reserve=JUDGEMENT_RESERVE, wait=30, analysis_dir=ANALYSIS_DIR, **folders):
    """Judge the open questions through the paid Message Batches API, each in a fresh conversation. Stops before the budget is passed."""
    folder, raw_dir, ids = analysis_dir / "semantic" / split, folders.get("raw_dir", RAW_DIR), {}
    for unit in packets(split, analysis_dir, **folders):
        ids.setdefault(unit["qid"], (unit["db_id"], []))[1].append(unit["candidate"])
    log = folder / "api" / "requests.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    spent = sum(json.loads(line)["cost"] for line in log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0.0
    wanted = [(judge, qid) for qid in ids if questions is None or qid in questions for judge in judges if not (folder / judge / f"{qid}.json").exists()]
    # One fresh conversation per open judgement, as many as the budget covers at the reserved price of a judgement
    talks = {f"{judge}-{qid}": [{"role": "user", "content": (folder / "packets" / f"{qid}.json").read_text(encoding="utf-8")}] for judge, qid in wanted[: max(int((budget - spent) / reserve), 0)]}
    client, costs, outcomes = (client or make_client()) if talks else client, [], {}
    for round_number in range(1, JUDGE_ROUNDS + 1):
        # Stop before a round that the budget may not cover, at the mean price of the requests so far
        if not talks or spent + len(talks) * (sum(costs) / len(costs) if costs else reserve / 3) > budget:
            break
        batch = client.messages.batches.create(requests=[{"custom_id": key, "params": {**JUDGE_REQUEST, "messages": messages}} for key, messages in talks.items()])
        print(f"Round {round_number}: {len(talks)} requests in batch {batch.id}, {spent:.2f} USD spent so far", flush=True)
        while True:
            time.sleep(wait)
            try:
                if client.messages.batches.retrieve(batch.id).processing_status == "ended":
                    break
            except anthropic.APIConnectionError:
                continue
        going = {}
        for result in client.messages.batches.results(batch.id):
            entry = result.to_dict()
            key, message = entry["custom_id"], entry["result"].get("message") or {}
            (judge, qid), usage, content = key.split("-"), message.get("usage") or {}, message.get("content") or []
            tokens = (usage.get("input_tokens") or 0) + CACHE_WRITE * (usage.get("cache_creation_input_tokens") or 0) + CACHE_READ * (usage.get("cache_read_input_tokens") or 0)
            cost = BATCH_SHARE * (JUDGE_PRICE[0] * tokens + JUDGE_PRICE[1] * (usage.get("output_tokens") or 0)) / 1_000_000
            reply = "".join(block["text"] for block in content if block["type"] == "text").strip()
            # A code fence around the answer is no part of it
            reply = reply.strip("`").removeprefix("json").strip() if reply.startswith("```") else reply
            if message.get("stop_reason") == "tool_use" and round_number < JUDGE_ROUNDS:
                # The judge looks at the data through the same guarded tool and the same view as the query command
                seen = [{"type": "tool_result", "tool_use_id": block["id"], "content": result_text(run_query(database_path(ids[qid][0], raw_dir), block["input"].get("sql", "")), 30)} for block in content if block["type"] == "tool_use"]
                note = [{"type": "text", "text": LAST_ROUND}] if round_number == JUDGE_ROUNDS - 1 else []
                going[key], outcomes[key] = [*talks[key], {"role": "assistant", "content": content}, {"role": "user", "content": seen + note}], "queries"
            elif message.get("stop_reason") == "end_turn" and sound(reply, qid, ids[qid][1]):
                # The answer is stored as the judge sent it
                (folder / judge).mkdir(exist_ok=True)
                (folder / judge / f"{qid}.json").write_text(reply + "\n", encoding="utf-8", newline="\n")
                outcomes[key] = "written"
            elif message.get("stop_reason") == "end_turn":
                # Rule 25: a refused answer is kept and never edited. The question stays open for a fresh conversation
                (folder / "refused").mkdir(exist_ok=True)
                (folder / "refused" / f"{key}-{batch.id}.txt").write_text(reply, encoding="utf-8", newline="\n")
                outcomes[key] = "refused"
            else:
                outcomes[key] = "open"
            costs.append(cost)
            spent += cost
            line = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "judge": judge, "qid": qid, "round": round_number, "batch": batch.id, "request": API_JUDGE_ID, "brief": BRIEF_ID, "model": JUDGE_MODEL, "cost": cost, "outcome": outcomes[key], "result": entry}
            with log.open("a", encoding="utf-8", newline="\n") as file:
                file.write(json.dumps(line, ensure_ascii=False) + "\n")
        talks = going
    # A judgement that never ended, or never started for the budget, is open: it is not guessed
    outcomes |= {f"{judge}-{qid}": "open" for judge, qid in wanted if outcomes.get(f"{judge}-{qid}", "queries") == "queries"}
    return {"spent": spent, "requests": len(costs)} | {name: sorted(key for key, outcome in outcomes.items() if outcome == name) for name in ("written", "refused", "open")}


def semantic_scores(split, logs=None, analysis_dir=ANALYSIS_DIR, results_dir=RESULTS_DIR, **folders):
    """One row per run with both metrics: the gold match of spec 05 and the semantic verdict of its result."""
    logs = logs or SEMANTIC_LOGS[split]
    table = judgements(split, analysis_dir, logs=logs, **folders).set_index("candidate")
    # The candidates are checked against the stored packets here too, so a run can never be tied to a result that was not judged
    answer = {(log, unit["qid"], language, mode): unit["candidate"] for unit in packets(split, analysis_dir, logs=logs, **folders) for log, language, mode in unit["runs"]}
    scores = pd.concat([pd.read_csv(results_dir / f"{name}_scores.csv").assign(log=name) for name in logs], ignore_index=True)
    scores["candidate"] = [answer.get(key, "") for key in zip(scores["log"], scores["qid"], scores["language"], scores["mode"])]
    # A run whose final statement did not run has given no answer
    for column, missing in (("verdict", "incorrect"), ("ambiguous", False), ("owner_verdict", "")):
        scores[column] = [table.loc[candidate, column] if candidate else missing for candidate in scores["candidate"]]
    return scores[["log", "qid", "language", "mode", "difficulty", "correct", "candidate", "verdict", "ambiguous", "owner_verdict"]].rename(columns={"verdict": "semantic"})


def both_metrics(scores, by):
    """Execution accuracy and semantic accuracy per group, with the upper bound that counts uncertain answers as right."""
    marked = scores.assign(right=scores["semantic"] == "correct", open=scores["semantic"] == "uncertain", checked=scores["owner_verdict"] != "")
    table = marked.groupby(by, sort=False).agg(runs=("correct", "size"), execution_accuracy=("correct", "mean"), semantic_accuracy=("right", "mean"), uncertain=("open", "sum"), validated=("checked", "sum"))
    return table.assign(semantic_upper=table["semantic_accuracy"] + table["uncertain"] / table["runs"])[["runs", "execution_accuracy", "semantic_accuracy", "semantic_upper", "uncertain", "validated"]]


def planned_tests(scores, uncertain_right=False):
    """The eleven planned tests of spec 05 and the twelve of spec 06, with the semantic verdict as the outcome."""
    marked = scores.assign(right=scores["semantic"].isin(["correct", "uncertain"] if uncertain_right else ["correct"]))
    first = comparisons(marked[marked["mode"].isin(MODES)], "right").assign(family="spec 05")
    return pd.concat([first, comparisons(marked, "right", **VERIFIER_TESTS).assign(family="spec 06")], ignore_index=True)


def agreement(table):
    """How often the two judges gave the same verdict, with Cohen's kappa over the three verdicts."""
    first, second = table["judge1_verdict"], table["judge2_verdict"]
    same = float((first == second).mean())
    chance = sum(float((first == verdict).mean() * (second == verdict).mean()) for verdict in VERDICTS)
    return {"results": len(table), "same verdict": int((first == second).sum()), "share": same, "kappa": (same - chance) / (1 - chance) if chance < 1 else 1.0}


def main(argv=None, results_dir=RESULTS_DIR, **folders):
    parser = argparse.ArgumentParser(description="Semantic evaluation of spec 12. Calls the paid API only with --api-budget.")
    parser.add_argument("what", choices=[*SEMANTIC_LOGS, "query"], help="a split to evaluate, or query to run one read-only statement from standard input")
    parser.add_argument("db_id", nargs="?", help="with query: the database to read")
    parser.add_argument("--api-budget", type=float, help="judge the open questions through the paid Message Batches API, with at most this many USD in the log of the split")
    parser.add_argument("--questions", help="with --api-budget: only these qids, separated by commas")
    parser.add_argument("--judges", default=",".join(JUDGES), help="with --api-budget: the folders to fill, api_check for the check of rule 30")
    options = parser.parse_args(argv)
    if options.what == "query":
        # The judges look at the data through the same guarded tool as the agent
        print(result_text(run_query(database_path(options.db_id, folders.get("raw_dir", RAW_DIR)), sys.stdin.read()), 30))
        return
    if options.api_budget is not None:
        report = api_judge(options.what, options.api_budget, options.questions.split(",") if options.questions else None, tuple(options.judges.split(",")), **folders)
        print(f"API judges ({JUDGE_MODEL}, request {API_JUDGE_ID}): {report['requests']} requests, {report['spent']:.2f} USD in the log | written: {len(report['written'])} | refused: {report['refused']} | open: {report['open']}")
    table = judgements(options.what, **folders)
    done = {judge: int(table.loc[table[f"{judge}_verdict"] != "", "qid"].nunique()) for judge in JUDGES}
    print(f"Semantic evaluation of {options.what}: {len(table)} candidates on {table['qid'].nunique()} questions | brief {BRIEF_ID} | questions judged: {done}")
    if (table["verdict"] == "").any():
        print("Next: every question needs both judges. Their files go into data/analysis/semantic/<split>/judge1 and judge2.")
        return
    scores = semantic_scores(options.what, results_dir=results_dir, **folders)
    path = results_dir / f"semantic_{options.what}.csv"
    scores.to_csv(path, **CSV_FORMAT)
    print(both_metrics(scores, ["mode", "language"]).round(3).to_string())
    checked = table["owner_verdict"] != ""
    print(f"Wrote {path.name} with {len(scores)} runs. Validated by the owner: {int(checked.sum())} of {len(table)} candidates, {int((checked & table['sample']).sum())} of the {int(table['sample'].sum())} in the sample.")


if __name__ == "__main__":
    main()
