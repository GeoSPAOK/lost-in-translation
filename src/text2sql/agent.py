"""Spec 04: the Text-to-SQL agent, its three modes and the run log."""

import argparse
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import anthropic
import pandas as pd

from text2sql.config import BENCHMARK_DIR, EFFORT, LANGUAGES, MAX_LESSONS, MAX_TOKENS, MODEL, MODES, PRICE_INPUT, PRICE_OUTPUT
from text2sql.config import RAW_DIR, ROOT, RUNS_DIR, SHOWN_CELL_CHARS, SHOWN_ROWS
from text2sql.db import result_text, run_query, schema_text
from text2sql.spider import database_path

SYSTEM_PROMPT = """\
You turn questions about a SQLite database into SQL.

The question is written in English or in Roman Urdu, which is Urdu typed in Latin letters, with no fixed spelling and often mixed with English words. The schema of the database comes with the question.

Answer by calling the run_sql tool with one SELECT statement. Every statement you send is taken as your answer to the question, so never send one just to look at the data.

- Return exactly the columns the question asks for and nothing extra.
- When the question asks for things without naming a column, return their name, not an id or a code.
- Use only tables and columns that exist in the schema.
- Copy names, numbers and quoted text from the question exactly as written.
- Do not ask for clarification. If the question is unclear, pick the most likely meaning."""

SQL_TOOL = {
    "name": "run_sql",
    "description": "Submit the SELECT statement that answers the question. It is run read-only on the SQLite database and its result comes back. Every call counts as an answer, so do not call it to inspect the data. Writes and every other kind of statement are refused.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {"sql": {"type": "string", "description": "One SQLite SELECT statement."}},
        "required": ["sql"],
        "additionalProperties": False,
    },
}
# Sent unchanged with every request, in every language and mode
REQUEST = {
    "model": MODEL,
    "max_tokens": MAX_TOKENS,
    "system": SYSTEM_PROMPT,
    "tools": [SQL_TOOL],
    "thinking": {"type": "adaptive", "display": "summarized"},
    "output_config": {"effort": EFFORT},
}
# The model may call the tool once per response, or not at all when it writes a lesson
ONE_CALL = {"type": "auto", "disable_parallel_tool_use": True}
NO_CALL = {"type": "none"}

# What the agent says after a failed attempt, by status. Every other failure gets the first line
ANSWER_ONLY = "Whatever you send is taken as your answer, so do not send a statement that only inspects the data."
RETRY = f"The statement failed. Send a corrected statement with run_sql. {ANSWER_ONLY}"
FEEDBACK = {
    "empty": f"The statement ran but returned no rows. If no rows is the right answer, send the same statement again to confirm it. Otherwise send a corrected statement. {ANSWER_ONLY}",
    "no_sql": "No SQL statement was received. Call run_sql with one SELECT statement.",
}
LESSON_REQUEST = "At least one statement for this question failed or returned no rows. Write one short sentence in English, 40 words at most, with a lesson that would help answer other questions on this database. Reply with the sentence only, without a label."


def question_prompt(schema, question, lessons=()):
    """First user message: the schema, the lessons from memory if there are any, then the question."""
    parts = [f"<schema>\n{schema}\n</schema>"]
    if lessons:
        parts.append("<lessons>\nLessons from earlier questions on this database:\n" + "\n".join(f"- {lesson}" for lesson in lessons) + "\n</lessons>")
    return "\n\n".join([*parts, f"<question>\n{question}\n</question>"])


# Fingerprint of everything that shapes a request, so one run log can never mix two prompts
SHAPE = [REQUEST, ONE_CALL, MODES, MAX_LESSONS, SHOWN_ROWS, SHOWN_CELL_CHARS, RETRY, FEEDBACK, LESSON_REQUEST, question_prompt("S", "Q", ["L"])]
PROMPT_ID = hashlib.sha256(json.dumps(SHAPE).encode()).hexdigest()[:12]


def make_client():
    """Claude client. The key comes from the environment or the .env file and is never printed."""
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, found, value = line.partition("=")
            if found and not name.strip().startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))
    return anthropic.Anthropic(max_retries=5)


def ask(client, messages, tool_choice=ONE_CALL):
    """Send one request with the fixed settings. Returns the response and its log entry."""
    started = time.perf_counter()
    response = client.messages.create(**REQUEST, tool_choice=tool_choice, messages=messages)
    usage = response.usage
    entry = {"llm_seconds": round(time.perf_counter() - started, 2), "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens}
    return response, {**entry, "stop_reason": response.stop_reason, "response": response.to_dict()}


def reply(call, result, note):
    """Next user message: the tool result when the model called the tool, then a note from the agent."""
    if call is None:
        return {"role": "user", "content": note}
    failed = result["status"] in ("error", "blocked", "timeout")
    outcome = {"type": "tool_result", "tool_use_id": call.id, "content": result_text(result), "is_error": failed}
    return {"role": "user", "content": [outcome, {"type": "text", "text": note}]}


def tidy(sql):
    """SQL text without extra spaces or a closing semicolon, used to spot a repeated statement."""
    return " ".join((sql or "").split()).rstrip("; ")


def answer(client, question, db_path, mode, lessons=()):
    """Answer one question in one mode. Returns every attempt, the final SQL and a new lesson if one was written."""
    messages = [{"role": "user", "content": question_prompt(schema_text(db_path), question, lessons)}]
    attempts, lesson = [], None
    while True:
        response, entry = ask(client, messages)
        # A tool call only counts when the response ended on it. A cut or refused response is never run
        call = next((block for block in response.content if block.type == "tool_use"), None) if response.stop_reason == "tool_use" else None
        sql = call.input["sql"] if call else None
        result = run_query(db_path, sql) if call else {"status": "no_sql", "error": f"The response ended with {response.stop_reason} and no tool call.", "rows": [], "truncated": False, "seconds": 0.0}
        # Empty result rule: sending the same statement again after an empty result confirms it
        confirmed = result["status"] == "empty" and bool(attempts) and attempts[-1]["status"] == "empty" and tidy(sql) == tidy(attempts[-1]["sql"])
        attempts.append({"sql": sql, "status": result["status"], "error": result["error"], "rows": len(result["rows"]), "truncated": result["truncated"], "sql_seconds": result["seconds"], **entry})
        messages.append({"role": "assistant", "content": response.content})
        usable = response.stop_reason in ("tool_use", "end_turn")
        if result["status"] == "ok" or confirmed or not usable or len(attempts) == MODES[mode]:
            break
        messages.append(reply(call, result, FEEDBACK.get(result["status"], RETRY)))

    # Reflexion: after a question with any failed attempt the model writes one lesson for its memory
    if mode == "reflexion" and usable and any(attempt["status"] != "ok" for attempt in attempts):
        response, entry = ask(client, [*messages, reply(call, result, LESSON_REQUEST)], NO_CALL)
        text = " ".join(" ".join(block.text for block in response.content if block.type == "text").split())
        lesson = {"text": text.removeprefix("Lesson:").strip()[:400], **entry}
    return {"lessons_used": list(lessons), "attempts": attempts, "lesson": lesson, "sql": sql, "status": attempts[-1]["status"]}


def run_cost(record):
    """USD cost of one run at list price, from the token counts of every request it made."""
    calls = record["attempts"] + ([record["lesson"]] if record["lesson"] else [])
    return sum(call["input_tokens"] * PRICE_INPUT + call["output_tokens"] * PRICE_OUTPUT for call in calls) / 1_000_000


def read_runs(name, runs_dir=RUNS_DIR):
    """Every run of a log as a list of records, empty when the log does not exist yet."""
    path = runs_dir / name / "runs.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []


def remember(memory, record):
    """Add the lesson of a finished run to the memory of its language and database."""
    lessons = memory.setdefault((record["language"], record["db_id"]), [])
    text = record["lesson"]["text"] if record["lesson"] else ""
    if text and text not in lessons:
        lessons.append(text)


def run_benchmark(split, name=None, budget=5.0, limit=None, workers=6, client=None, benchmark_dir=BENCHMARK_DIR, runs_dir=RUNS_DIR, raw_dir=RAW_DIR):
    """Run a split in both languages and all three modes, appending to the run log. Safe to stop and rerun."""
    name = name or split
    questions = {language: pd.read_csv(benchmark_dir / f"{split}_{language}.csv") for language in LANGUAGES}
    records = read_runs(name, runs_dir)
    if any(record["prompt"] != PROMPT_ID for record in records):
        raise SystemExit(f"The log '{name}' was made with another prompt or setting. Pick a new --name or move the old folder away.")
    done = {(record["qid"], record["language"], record["mode"]) for record in records}
    memory, spent = {}, sum(run_cost(record) for record in records)
    for record in records:
        remember(memory, record)
    client = client or make_client()

    def run_one(job):
        language, mode, row, lessons = job
        about = {"qid": row.qid, "language": language, "mode": mode, "db_id": row.db_id, "difficulty": row.difficulty, "question": row.question}
        settings = {"model": MODEL, "effort": EFFORT, "prompt": PROMPT_ID, "started": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        return {**about, **answer(client, row.question, database_path(row.db_id, raw_dir), mode, lessons), **settings}

    log_path = runs_dir / name / "runs.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(workers) as pool, open(log_path, "a", encoding="utf-8", newline="\n") as log:
        # One question at a time in the fixed order, its six conditions side by side
        for position in range(len(questions["en"]))[:limit]:
            jobs = []
            for language in LANGUAGES:
                row = questions[language].iloc[position]
                # Only the reflexion mode reads the memory, and only that of its own language and database
                lessons = {"reflexion": memory.get((language, row.db_id), [])[-MAX_LESSONS:]}
                jobs += [(language, mode, row, lessons.get(mode, [])) for mode in MODES if (row.qid, language, mode) not in done]
            if not jobs:
                continue
            if spent >= budget:
                print(f"Stopped before {row.qid}: the log has cost {spent:.2f} USD and the budget is {budget:.2f} USD. Raise --budget to go on.")
                break
            try:
                for record in pool.map(run_one, jobs):
                    log.write(json.dumps(record, ensure_ascii=False) + "\n")
                    # Flush each line so a killed run never leaves half a record
                    log.flush()
                    remember(memory, record)
                    spent += run_cost(record)
            except anthropic.APIError as error:
                print(f"Stopped by an API error, {type(error).__name__}: {error}. Run the same command again to continue.")
                break
            print(f"{row.qid}  {len(jobs)} runs  {spent:.2f} USD so far", flush=True)
    print(f"Log: {log_path} | runs: {len(read_runs(name, runs_dir))} | cost: {spent:.2f} USD")
    return log_path


def main():
    parser = argparse.ArgumentParser(description="Run the agent on the pilot or the test questions.")
    parser.add_argument("split", choices=["pilot", "test"])
    parser.add_argument("--name", help="folder under data/runs, default is the split name")
    parser.add_argument("--budget", type=float, default=5.0, help="stop once the log has cost this many USD")
    parser.add_argument("--limit", type=int, help="only the first N questions")
    parser.add_argument("--workers", type=int, default=6, help="requests sent side by side")
    run_benchmark(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
