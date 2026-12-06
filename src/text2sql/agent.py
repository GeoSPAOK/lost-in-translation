"""Specs 04, 06, 07, 09 and 11: the Text-to-SQL agent, its modes, the verifier, the checks and the run log."""

import argparse
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import anthropic
import pandas as pd

from text2sql.checks import SHAPE as CHECK_SHAPE
from text2sql.checks import check_statement
from text2sql.config import BENCHMARK_DIR, CHECKED_MODES, EFFORT, LANGUAGES, MAX_LESSONS, MAX_TOKENS, MODEL, MODES, PRICES
from text2sql.config import RAW_DIR, ROOT, RUNS_DIR, SHOWN_CELL_CHARS, SHOWN_ROWS, VERIFIER_MODES
from text2sql.db import RAN, result_text, run_query, schema_text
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

# Spec 06: the verifier reads the question, the schema, a statement and the rows it returned, and accepts or rejects it
VERIFIER_PROMPT = """\
You review SQL that another program wrote for a question about a SQLite database.

The question is written in English or in Roman Urdu, which is Urdu typed in Latin letters, with no fixed spelling and often mixed with English words. You receive the schema of the database, the question, the SELECT statement written for it and the result it returned: the number of rows, the column names and the first rows. When other statements were tried for this question before, you receive them too, each with what it returned.

Decide whether the statement answers the question, then call the give_verdict tool.

The statement had to follow these rules, so judge it by them:
- Return exactly the columns the question asks for and nothing extra.
- When the question asks for things without naming a column, return their name, not an id or a code.
- Use only tables and columns that exist in the schema.
- Copy names, numbers and quoted text from the question exactly as written.
- If the question is unclear, pick the most likely meaning.

Reject only when you can name a concrete mistake: a wrong table or column, a condition that is missing, wrong or not asked for, a wrong join, grouping, count, sort order or limit, or columns that do not fit the question. Say what is wrong and what the statement should do instead. Do not ask for a statement that was already tried.

Accept a statement that is a reasonable reading of the question, even if you would have written it another way. You see only the first rows of the result, so do not reject on a guess about what the tables hold."""

VERDICT_TOOL = {
    "name": "give_verdict",
    "description": "Report your verdict on the statement.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "verdict": {"type": "string", "enum": ["accept", "reject"], "description": "accept when the statement answers the question, reject when it has a concrete mistake."},
            "problem": {"type": "string", "description": "For reject: what is wrong and what the statement should do instead, in one or two short sentences. Empty for accept."},
        },
        "required": ["verdict", "problem"],
        "additionalProperties": False,
    },
}
# The verifier request differs from the SQL request in its system prompt and its tool, and in nothing else
VERIFIER_REQUEST = {**REQUEST, "system": VERIFIER_PROMPT, "tools": [VERDICT_TOOL]}
OBJECTION ="The statement ran, but a reviewer who compared it and its result with the question did not accept it.\n\n<objection>\n{problem}\n</objection>\n\nIf the objection is right, send a corrected statement with run_sql. If your statement is right as it is, send the same statement again to confirm it. " + ANSWER_ONLY
VERIFIER_LESSON_REQUEST = "At least one statement for this question failed, returned no rows or was not accepted by the reviewer. Write one short sentence in English, 40 words at most, with a lesson that would help answer other questions on this database. Reply with the sentence only, without a label."
# Spec 11: what the agent says after a statement that ran, when the checks of Python have something to report
CHECK_NOTES = {
    "ok": "The statement ran. A program compared it with the question and the database and found the following.\n\n<checks>\n{facts}\n</checks>\n\nThese are facts about the data, not a verdict on your answer. If they point to a mistake, send a corrected statement with run_sql. If your statement is right as it is, send the same statement again to confirm it. " + ANSWER_ONLY,
    "empty": "The statement ran but returned no rows. A program compared it with the question and the database and found the following.\n\n<checks>\n{facts}\n</checks>\n\nIf no rows is the right answer, send the same statement again to confirm it. Otherwise send a corrected statement. " + ANSWER_ONLY,
}
STORED_AS_WRITTEN = "Stored exactly as the statement writes it: {texts}."
CHECKED_LESSON_REQUEST = "At least one statement for this question failed, returned no rows or got a finding from a check against the database. Write one short sentence in English, 40 words at most, with a lesson that would help answer other questions on this database. Reply with the sentence only, without a label."
# Fingerprint of everything the checks add. A log of the checked modes stores it next to the first fingerprint
CHECKS_ID = hashlib.sha256(json.dumps([CHECKED_MODES, CHECK_NOTES, STORED_AS_WRITTEN, CHECKED_LESSON_REQUEST, CHECK_SHAPE]).encode()).hexdigest()[:12]
# The modes with memory, and the lesson request each of them sends
LESSON_REQUESTS = {"reflexion": LESSON_REQUEST, "verified_reflexion": VERIFIER_LESSON_REQUEST, "checked_reflexion": CHECKED_LESSON_REQUEST}


def review_prompt(asked, sql, shown, earlier=()):
    """Message for the verifier: schema and question, the statements tried before, then the statement and its rows."""
    parts = [asked]
    if earlier:
        tried = "\n\n".join(f"{old_sql}\n{old_shown}" + (f"\nObjection of the reviewer: {problem}" if problem else "") for old_sql, old_shown, problem in earlier)
        parts.append(f"<earlier>\nStatements tried before this one, each with what it returned:\n\n{tried}\n</earlier>")
    return "\n\n".join([*parts, f"<statement>\n{sql}\n</statement>", f"<result>\n{shown}\n</result>"])


def verifier_id(request=VERIFIER_REQUEST):
    """Fingerprint of everything a verifier adds. A verifier log stores it next to the fingerprint above."""
    shape = [request, VERIFIER_MODES, OBJECTION, VERIFIER_LESSON_REQUEST, review_prompt("A", "X", "R", [("E", "S", "P")])]
    return hashlib.sha256(json.dumps(shape).encode()).hexdigest()[:12]


# The verifier of spec 06, the same model as the generator. Spec 07 sends the same request to another model
VERIFIER_ID = verifier_id()


def make_client():
    """Claude client. The key comes from the environment or the .env file and is never printed."""
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, found, value = line.partition("=")
            if found and not name.strip().startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))
    return anthropic.Anthropic(max_retries=5)


def ask(client, messages, tool_choice=ONE_CALL, request=REQUEST):
    """Send one request with the fixed settings. Returns the response and its log entry."""
    started = time.perf_counter()
    response = client.messages.create(**request, tool_choice=tool_choice, messages=messages)
    usage = response.usage
    entry = {"llm_seconds": round(time.perf_counter() - started, 2), "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens}
    return response, {**entry, "model": request["model"], "stop_reason": response.stop_reason, "response": response.to_dict()}


def tool_call(response):
    """The tool call a response ended on. A cut or refused response has none, so it is never used."""
    return next((block for block in response.content if block.type == "tool_use"), None) if response.stop_reason == "tool_use" else None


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


def verify(client, schema, question, sql, result, earlier=(), request=VERIFIER_REQUEST):
    """Ask the verifier whether a statement and its rows answer the question. Returns its verdict and the log entry."""
    prompt = review_prompt(question_prompt(schema, question), sql, result_text(result), earlier)
    response, entry = ask(client, [{"role": "user", "content": prompt}], request=request)
    call = tool_call(response)
    # A response without a verdict leaves the statement accepted
    verdict = call.input if call else {"verdict": None, "problem": ""}
    return {"verdict": verdict["verdict"], "problem": verdict["problem"], **entry}


def answer(client, question, db_path, mode, lessons=(), verifier_request=VERIFIER_REQUEST):
    """Answer one question in one mode. Returns every attempt, the final SQL and a new lesson if one was written."""
    schema = schema_text(db_path)
    messages = [{"role": "user", "content": question_prompt(schema, question, lessons)}]
    attempts, earlier, told, lesson, troubled, verified = [], [], [], None, False, mode in VERIFIER_MODES
    limit = {**MODES, **VERIFIER_MODES, **CHECKED_MODES}[mode]
    while True:
        response, entry = ask(client, messages)
        # A tool call only counts when the response ended on it. A cut or refused response is never run
        call = tool_call(response)
        sql = call.input["sql"] if call else None
        result = run_query(db_path, sql) if call else {"status": "no_sql", "error": f"The response ended with {response.stop_reason} and no tool call.", "rows": [], "truncated": False, "seconds": 0.0}
        ran = result["status"] in RAN
        # Sending a statement that ran once more confirms it: after an empty result, or after an objection of the verifier
        kept = ran and bool(attempts) and attempts[-1]["status"] in RAN and tidy(sql) == tidy(attempts[-1]["sql"])
        attempts.append({"sql": sql, "status": result["status"], "error": result["error"], "rows": len(result["rows"]), "truncated": result["truncated"], "sql_seconds": result["seconds"], **entry})
        messages.append({"role": "assistant", "content": response.content})
        usable = response.stop_reason in ("tool_use", "end_turn")
        # The result decides first: rows are accepted, and so is a statement that was sent again to confirm it
        accepted, note = result["status"] == "ok" or kept, FEEDBACK.get(result["status"], RETRY)
        if verified:
            # The verifier judges a statement that returned rows, as long as a retry could still follow
            review = verify(client, schema, question, sql, result, earlier, verifier_request) if result["status"] == "ok" and not kept and len(attempts) < limit else None
            attempts[-1]["review"] = review
            rejected = bool(review) and review["verdict"] == "reject"
            if rejected:
                accepted, note = False, OBJECTION.format(problem=review["problem"])
            # A later verdict is told what this statement returned and which objection it got
            if call:
                earlier.append((sql, result_text(result), review["problem"] if rejected else ""))
        if mode in CHECKED_MODES:
            # Spec 11: Python checks a statement that ran, as long as a retry could still follow
            found = check_statement(db_path, question, sql, result, told) if ran and not kept and len(attempts) < limit else None
            attempts[-1]["checks"] = found
            facts = list(found["problems"]) if found else []
            # After an empty result the model also learns which of its texts the database does hold
            if found and found["stored"] and result["status"] == "empty":
                facts.append(STORED_AS_WRITTEN.format(texts=", ".join(found["stored"])))
            if facts:
                accepted, note = accepted and not found["problems"], CHECK_NOTES[result["status"]].format(facts="\n".join(f"- {fact}" for fact in facts))
                told += found["problems"]
        troubled = troubled or not accepted
        if accepted or not usable or len(attempts) == limit:
            break
        messages.append(reply(call, result, note))

    # Memory: after a question with a failed or rejected attempt the model writes one lesson
    if mode in LESSON_REQUESTS and usable and troubled:
        response, entry = ask(client, [*messages, reply(call, result, LESSON_REQUESTS[mode])], NO_CALL)
        text = " ".join(" ".join(block.text for block in response.content if block.type == "text").split())
        lesson = {"text": text.removeprefix("Lesson:").strip()[:400], **entry}
    return {"lessons_used": list(lessons), "attempts": attempts, "lesson": lesson, "sql": sql, "status": attempts[-1]["status"]}


def run_requests(record):
    """Every request of one run: its attempts, the verdicts of the verifier and the lesson."""
    reviews = [attempt["review"] for attempt in record["attempts"] if attempt.get("review")]
    return [*record["attempts"], *reviews, *([record["lesson"]] if record["lesson"] else [])]


def run_cost(record):
    """USD cost of one run at list price, from the token counts of every request it made."""
    # An entry names its model since spec 07. Every older entry came from the one model of the first experiments
    prices = [(call, PRICES[call.get("model", MODEL)]) for call in run_requests(record)]
    return sum(call["input_tokens"] * price_in + call["output_tokens"] * price_out for call, (price_in, price_out) in prices) / 1_000_000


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


def run_benchmark(split, name=None, budget=5.0, limit=None, workers=6, verifier=False, verifier_model=None, checks=False, languages=tuple(LANGUAGES), client=None, benchmark_dir=BENCHMARK_DIR, runs_dir=RUNS_DIR, raw_dir=RAW_DIR):
    """Run a split in its languages and every mode of one experiment, appending to the run log. Safe to stop and rerun."""
    # Spec 07: the verifier may be another model. Naming one selects the verifier experiment
    verifier, verifier_request = verifier or bool(verifier_model), {**VERIFIER_REQUEST, "model": verifier_model or MODEL}
    if verifier_request["model"] not in PRICES:
        raise SystemExit(f"The model '{verifier_model}' has no list price in config.PRICES, so its cost could not be tracked.")
    # The verifier experiment has its own modes, its own log and a stamp with both fingerprints
    modes, stamp = (VERIFIER_MODES, f"{PROMPT_ID}+{verifier_id(verifier_request)}") if verifier else (MODES, PROMPT_ID)
    # Spec 11: the checked modes are a third experiment, with the fingerprint of the checks in its stamp
    if checks and verifier:
        raise SystemExit("Pick one of --verifier and --checks. Each experiment has a log of its own.")
    if checks:
        modes, stamp = CHECKED_MODES, f"{PROMPT_ID}+{CHECKS_ID}"
    name = name or split + ("_verified" if verifier else "_checked" if checks else "")
    # Spec 09: a split may name its own languages, each with a file of questions and a memory of its own
    questions = {language: pd.read_csv(benchmark_dir / f"{split}_{language}.csv") for language in languages}
    records = read_runs(name, runs_dir)
    if any(record["prompt"] != stamp for record in records):
        raise SystemExit(f"The log '{name}' was made with another prompt or setting. Pick a new --name or move the old folder away.")
    done = {(record["qid"], record["language"], record["mode"]) for record in records}
    memory, spent = {}, sum(run_cost(record) for record in records)
    for record in records:
        remember(memory, record)
    client = client or make_client()

    def run_one(job):
        language, mode, row, lessons = job
        about = {"qid": row.qid, "language": language, "mode": mode, "db_id": row.db_id, "difficulty": row.difficulty, "question": row.question}
        settings = {"model": MODEL, "effort": EFFORT, "prompt": stamp, "started": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        return {**about, **answer(client, row.question, database_path(row.db_id, raw_dir), mode, lessons, verifier_request), **settings}

    log_path = runs_dir / name / "runs.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(workers) as pool, open(log_path, "a", encoding="utf-8", newline="\n") as log:
        # One question at a time in the fixed order, its conditions side by side
        for position in range(len(questions[languages[0]]))[:limit]:
            jobs = []
            for language in languages:
                row = questions[language].iloc[position]
                # Only a mode with memory reads it, and only the lessons of its own language and database
                lessons = memory.get((language, row.db_id), [])[-MAX_LESSONS:]
                jobs += [(language, mode, row, lessons if mode in LESSON_REQUESTS else []) for mode in modes if (row.qid, language, mode) not in done]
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
    parser.add_argument("--verifier", action="store_true", help="run the two verifier modes of spec 06, into the folder <split>_verified")
    parser.add_argument("--verifier-model", help="spec 07: run the verifier modes with this model as verifier, give a new --name with it")
    parser.add_argument("--checks", action="store_true", help="run the two checked modes of spec 11, into the folder <split>_checked")
    run_benchmark(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
