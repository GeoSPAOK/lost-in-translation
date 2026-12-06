"""Spec 10: chat demo. Ask the shop database a question in Roman Urdu or English and see the SQL and its rows."""

import pandas as pd
import streamlit as st

from text2sql import agent
from text2sql.config import DEMO_DIR, MAX_LESSONS, MODES
from text2sql.db import RAN, run_query, schema_text
from text2sql.shop import SHOP, build_shop, shop_questions
from text2sql.spider import database_path

MODE_NAMES = {"single": "Single attempt", "correction": "Self-correction", "reflexion": "Self-correction with memory"}
CAUTION = "The statement ran. That does not prove the answer is right, so read the SQL before you trust the rows."


def ask_shop(question, mode, db_path, state):
    """Answer one question with the agent of spec 04 and return what the page shows for it."""
    lessons = state["lessons"][-MAX_LESSONS:] if mode == "reflexion" else []
    outcome = agent.answer(state["client"], question, db_path, mode, lessons)
    # The final statement runs once more through the guarded tool to get the rows for the table
    result = run_query(db_path, outcome["sql"]) if outcome["status"] in RAN else None
    lesson = outcome["lesson"]["text"] if outcome["lesson"] else ""
    if lesson and lesson not in state["lessons"]:
        state["lessons"].append(lesson)
    state["spent"] += agent.run_cost(outcome)
    return {
        "question": question,
        "mode": mode,
        "sql": outcome["sql"],
        "status": outcome["status"],
        "attempts": [{name: attempt[name] for name in ("sql", "status", "error", "rows")} for attempt in outcome["attempts"]],
        # Two columns may share a name, a table on the page needs each name once
        "table": pd.DataFrame(result["rows"], columns=[f"{name} ({place})" if result["columns"].count(name) > 1 else name for place, name in enumerate(result["columns"], start=1)]) if result else None,
        "lesson": lesson,
        "cents": 100 * agent.run_cost(outcome),
        "seconds": sum(attempt["llm_seconds"] + attempt["sql_seconds"] for attempt in outcome["attempts"]),
    }


def show(turn):
    """Draw one finished question: the rows, the SQL, and every attempt when there was more than one."""
    st.chat_message("user").write(turn["question"])
    with st.chat_message("assistant"):
        if turn["status"] == "ok":
            st.dataframe(turn["table"], hide_index=True)
            st.caption(CAUTION)
        elif turn["status"] == "empty":
            st.info("The statement ran and returned no rows.")
        else:
            st.warning(f"No statement ran: {turn['attempts'][-1]['error']}")
        if turn["sql"]:
            st.code(turn["sql"], language="sql")
        st.caption(f"{MODE_NAMES[turn['mode']]} | statements: {len(turn['attempts'])} | {turn['seconds']:.1f} seconds | {turn['cents']:.2f} cents")
        if len(turn["attempts"]) > 1:
            with st.expander("Every statement of this answer"):
                for number, attempt in enumerate(turn["attempts"], start=1):
                    st.markdown(f"**Statement {number}:** {attempt['status']}, {attempt['rows']} rows. {attempt['error']}")
                    st.code(attempt["sql"] or "", language="sql")
        if turn["lesson"]:
            st.caption(f"Lesson written to memory: {turn['lesson']}")


st.set_page_config(page_title="Dukaan Chat")
db_path = database_path(SHOP, DEMO_DIR)
if not db_path.exists():
    build_shop(db_path)
state = st.session_state
for name, start in (("turns", []), ("lessons", []), ("spent", 0.0)):
    state.setdefault(name, start)

st.title("Dukaan Chat")
st.write("Ask the shop database a question in Roman Urdu or in English. The agent writes one SQL statement, runs it read-only and shows the rows.")
with st.sidebar:
    mode = st.radio("Mode", list(MODES), index=1, format_func=MODE_NAMES.get)
    st.caption("Single attempt sends one statement. Self-correction retries after an SQL error or an empty result. Memory also keeps one lesson per failed question for this session.")
    st.metric("Cost of this session", f"{100 * state['spent']:.2f} cents")
    st.subheader("Try one")
    picked = next((text for text in shop_questions()["question_ur"].head(6) if st.button(text)), None)
    with st.expander("Tables of the shop"):
        st.code(schema_text(db_path), language="sql")
    if state["lessons"]:
        with st.expander(f"Lessons in memory: {len(state['lessons'])}"):
            for lesson in state["lessons"]:
                st.write(lesson)

for turn in state["turns"]:
    show(turn)
question = st.chat_input("Sawal likhein, for example: March 2026 mein kitni sales hui?") or picked
if question:
    try:
        # The key is read from the environment or the .env file and never shown on the page
        if "client" not in state:
            state["client"] = agent.make_client()
        with st.spinner("Writing and running the SQL..."):
            turn = ask_shop(question, mode, db_path, state)
    except Exception as error:
        st.chat_message("user").write(question)
        st.error(f"The request failed, {type(error).__name__}. Check that ANTHROPIC_API_KEY is set in the .env file and that the network works.")
    else:
        # Draw the page again, so the new answer and the new cost both show
        state["turns"].append(turn)
        st.rerun()
