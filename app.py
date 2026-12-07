"""Spec 10: chat demo. Ask the shop database a question in Roman Urdu or English and see the SQL and its rows. Spec 14 checks each question first."""

import hmac
import os
from datetime import date

import pandas as pd
import streamlit as st

from text2sql import agent
from text2sql.config import DEMO_DIR, MAX_LESSONS, MODES
from text2sql.db import RAN, run_query, schema_text
from text2sql.guard import catalogue, check_reading, explain_result, finding, read_question, shop_records
from text2sql.shop import SHOP, build_shop, shop_questions
from text2sql.spider import database_path

MODE_NAMES = {"single": "Single attempt", "correction": "Self-correction", "reflexion": "Self-correction with memory"}
CAUTION = "The statement ran. That does not prove the answer is right, so read the SQL before you trust the rows."
QUESTION_CHARS = 300


def ask_shop(question, mode, db_path, state, records):
    """Read one question, check it against the records of the shop and, when nothing stops it, answer it with the agent of spec 04."""
    reading, entry = read_question(state["client"], question, records, date.today().isoformat())
    findings, checked = check_reading(reading, records) if reading else ([], [])
    english = reading["english"].strip() if reading else ""
    # A question that is already English is shown once
    if " ".join(english.casefold().split()).strip(" ?.!") == " ".join(question.casefold().split()).strip(" ?.!"):
        english = ""
    cost, seconds = agent.run_cost({"attempts": [entry], "lesson": None}), entry["llm_seconds"]
    turn = {"question": question, "english": english, "mode": mode, "findings": findings, "checked": checked, "read": bool(reading), "sql": None, "attempts": [], "table": None, "cut": False, "lesson": ""}
    if not any(found["stops"] for found in findings):
        # The English wording shows at once. The agent gets the question exactly as it was typed
        if english:
            st.chat_message("assistant").markdown(f"**In English:** {english}")
        lessons = state["lessons"][-MAX_LESSONS:] if mode == "reflexion" else []
        outcome = agent.answer(state["client"], question, db_path, mode, lessons)
        last = outcome["attempts"][-1]
        # Without a statement the words of the model are the reason to show
        words = " ".join(block["text"] for block in last["response"]["content"] if block["type"] == "text") if not outcome["sql"] else ""
        # The final statement runs once more through the guarded tool to get the rows for the table
        result = run_query(db_path, outcome["sql"]) if outcome["status"] in RAN else {"status": outcome["status"], "rows": [], "error": words or last["error"]}
        after = explain_result(result)
        if after is None:
            # Two columns may share a name, a table on the page needs each name once
            table = pd.DataFrame(result["rows"], columns=[f"{name} ({place})" if result["columns"].count(name) > 1 else name for place, name in enumerate(result["columns"], start=1)])
            # A cell without a value says so in words
            turn["table"] = table.astype(object).where(table.notna(), "no value") if table.isna().any().any() else table
        lesson = outcome["lesson"]["text"] if outcome["lesson"] else ""
        if lesson and lesson not in state["lessons"]:
            state["lessons"].append(lesson)
        turn |= {
            "findings": [*findings, *([after] if after else [])],
            "sql": outcome["sql"],
            "attempts": [{name: attempt[name] for name in ("sql", "status", "error", "rows")} for attempt in outcome["attempts"]],
            "cut": result.get("truncated", False),
            "lesson": lesson,
        }
        cost += agent.run_cost(outcome)
        seconds += sum(attempt["llm_seconds"] + attempt["sql_seconds"] for attempt in outcome["attempts"])
    state["spent"] += cost
    return {**turn, "cents": 100 * cost, "seconds": seconds}


def notice(found):
    """Draw one finding: its title, a line in Roman Urdu and a line in English. A technical reason is folded away."""
    technical = found["kind"] == "failed"
    box = st.warning if found["stops"] else st.info
    box("\n\n".join(part for part in (f"**{found['title']}**", found["urdu"], found["english"], "" if technical else found["detail"]) if part))
    if technical and found["detail"]:
        with st.expander("Technical detail"):
            st.write(found["detail"])


def show(turn):
    """Draw one finished question: its English wording, the findings, the rows, the SQL, and every attempt when there was more than one."""
    st.chat_message("user").write(turn["question"])
    with st.chat_message("assistant"):
        if turn["english"]:
            st.markdown(f"**In English:** {turn['english']}")
        for found in turn["findings"]:
            notice(found)
        if turn["table"] is not None:
            st.dataframe(turn["table"], hide_index=True)
            st.caption(CAUTION + (" The result is longer than the rows shown." if turn["cut"] else ""))
        if turn["sql"]:
            st.code(turn["sql"], language="sql")
        sent = f"{MODE_NAMES[turn['mode']]} | statements: {len(turn['attempts'])}" if turn["attempts"] else "Stopped before the agent, no statement was sent"
        st.caption(f"{sent} | {turn['seconds']:.1f} seconds | {turn['cents']:.2f} cents")
        if turn["checked"]:
            *first, last = turn["checked"]
            st.caption(((", ".join(first) + " and " if first else "") + last).capitalize() + " checked against the database.")
        elif not turn["read"]:
            st.caption("The question could not be checked against the database.")
        if len(turn["attempts"]) > 1:
            with st.expander("Every statement of this answer"):
                for number, attempt in enumerate(turn["attempts"], start=1):
                    st.markdown(f"**Statement {number}:** {attempt['status']}, {attempt['rows']} rows. {attempt['error']}")
                    st.code(attempt["sql"] or "", language="sql")
        if turn["lesson"]:
            st.caption(f"Lesson written to memory: {turn['lesson']}")


@st.cache_resource
def usage():
    """Questions asked today by all visitors together. Kept in memory, so a restart of the page sets it back."""
    return {"day": "", "asked": 0}


st.set_page_config(page_title="Dukaan Chat")
# On the hosted page the key, the password and the limits come from the secrets of the app, which Streamlit copies into the environment
st.secrets.load_if_toml_exists()
# Every question costs money, so the page answers only so many per visit and per day
per_visit, per_day = int(os.environ.get("QUESTIONS_PER_VISIT", 10)), int(os.environ.get("QUESTIONS_PER_DAY", 50))
db_path = database_path(SHOP, DEMO_DIR)
if not db_path.exists():
    build_shop(db_path)
state = st.session_state
for name, start in (("turns", []), ("lessons", []), ("spent", 0.0), ("asked", 0)):
    state.setdefault(name, start)

st.title("Dukaan Chat")
# With APP_PASSWORD set, only a visitor who knows it gets to the chat
password = os.environ.get("APP_PASSWORD", "")
if password and not state.get("unlocked"):
    typed = st.text_input("Password", type="password")
    if hmac.compare_digest(typed.encode(), password.encode()):
        state["unlocked"] = True
        st.rerun()
    if typed:
        st.error("Wrong password.")
    st.stop()

st.write("Ask the shop database a question in Roman Urdu or in English. The page first checks the question against the records of the shop and shows it in English. Then the agent writes one SQL statement, runs it read-only and shows the rows.")
st.caption("The shop and its data are made up. Questions are sent to the Claude API, so do not type personal data.")
# Spec 14: the records every question is checked against, read from the database on each run of the page
records = shop_records(db_path)
with st.sidebar:
    mode = st.radio("Mode", list(MODES), index=1, format_func=MODE_NAMES.get)
    st.caption("Single attempt sends one statement. Self-correction retries after an SQL error or an empty result. Memory also keeps one lesson per failed question for this session.")
    st.metric("Cost of this session", f"{100 * state['spent']:.2f} cents")
    st.caption(f"Questions left in this visit: {max(per_visit - state['asked'], 0)} of {per_visit}")
    st.subheader("What you can ask about")
    for title, lines in catalogue(records).items():
        st.markdown(f"**{title}**\n" + "\n".join(f"- {line}" for line in lines))
    st.caption("The dates are fixed: sales exist only in the period above. Words like today or last month count from the real date, so name the month, for example March 2026.")
    st.subheader("Try one")
    # Hovering over an example shows its English wording
    examples = shop_questions().head(6)
    picked = next((urdu for urdu, english in zip(examples["question_ur"], examples["question_en"]) if st.button(urdu, help=english)), None)
    with st.expander("Tables of the shop"):
        st.code(schema_text(db_path), language="sql")
    if state["lessons"]:
        with st.expander(f"Lessons in memory: {len(state['lessons'])}"):
            for lesson in state["lessons"]:
                st.write(lesson)

for turn in state["turns"]:
    show(turn)
question = st.chat_input("Sawal likhein, for example: March 2026 mein kitni sales hui?", max_chars=QUESTION_CHARS) or picked
today, shared = date.today().isoformat(), usage()
if shared["day"] != today:
    shared.update(day=today, asked=0)
if question and (state["asked"] >= per_visit or shared["asked"] >= per_day):
    st.warning(f"Every question costs money, so this demo answers {per_visit} questions per visit and {per_day} per day. That limit is reached. Please come back tomorrow.")
elif question:
    state["asked"] += 1
    shared["asked"] += 1
    st.chat_message("user").write(question)
    try:
        # The key is read from the environment or the .env file and never shown on the page
        if "client" not in state:
            state["client"] = agent.make_client()
        with st.spinner("Checking the question, then writing and running the SQL..."):
            turn = ask_shop(question, mode, db_path, state, records)
    except Exception as error:
        # A failed request is said in plain words, with the kind of error in small print for the owner
        notice(finding("service"))
        st.caption(f"Technical detail: {type(error).__name__}. If this stays, the owner checks ANTHROPIC_API_KEY, in the .env file or in the secrets of the hosted page, and the network.")
    else:
        # Draw the page again, so the new answer and the new cost both show
        state["turns"].append(turn)
        st.rerun()
