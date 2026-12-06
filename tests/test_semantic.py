"""Spec 12: the semantic evaluation. Hand-written judgement files stand in for the judges, so no model is called."""

import io
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from text2sql import agent, checks, db
from text2sql.config import ANALYSIS_DIR, RAW_DIR, RESULTS_DIR
from text2sql.evaluation import VERIFIER_TESTS, comparisons
from text2sql.semantic import API_TASK, BRIEF, BRIEF_ID, JUDGE_MODEL, JUDGE_REQUEST, JUDGES, OWNER, TASK, VERDICTS, agreement, api_judge, both_metrics, candidates, judgements, main, packets, planned_tests, semantic_scores
from text2sql.spider import database_path
from text2sql.translation import read_sheet

GOLD = "SELECT name FROM items WHERE price > 500"
SAME = "select name from items where price>500"
OTHER = "SELECT name FROM items"
COUNT = "SELECT count(*) FROM items"
# (qid, language, mode, final statement, right by the gold match)
RUNS = [("M1", "en", "single", SAME, True), ("M1", "ur", "single", OTHER, False), ("M1", "en", "correction", "SELECT colour FROM items", False), ("M2", "en", "single", COUNT, True), ("M2", "ur", "single", COUNT, True)]


@pytest.fixture
def project(tmp_path):
    """A tiny project: one database, two questions, one scored log with five runs."""
    path = database_path("shop", tmp_path / "raw")
    path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE items (name TEXT, price REAL)")
        connection.executemany("INSERT INTO items VALUES (?, ?)", [("shirt", 1200.0), ("cap", 300.0)])
        connection.commit()
    for name in ("benchmark", "results", "analysis", "runs/mini"):
        (tmp_path / name).mkdir(parents=True)
    questions = [("M1", "Which items cost more than 500?", GOLD), ("M2", "How many items are there?", COUNT)]
    pd.DataFrame([{"qid": qid, "db_id": "shop", "difficulty": "easy", "question": question, "gold_sql": gold} for qid, question, gold in questions]).to_csv(tmp_path / "benchmark" / "mini_en.csv", index=False)
    records = [{"qid": qid, "language": language, "mode": mode, "db_id": "shop", "sql": sql} for qid, language, mode, sql, _ in RUNS]
    (tmp_path / "runs" / "mini" / "runs.jsonl").write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    pd.DataFrame([{"qid": qid, "language": language, "mode": mode, "difficulty": "easy", "correct": right} for qid, language, mode, _, right in RUNS]).to_csv(tmp_path / "results" / "mini_scores.csv", index=False)
    return {"logs": ("mini",), "analysis_dir": tmp_path / "analysis", "benchmark_dir": tmp_path / "benchmark", "runs_dir": tmp_path / "runs", "raw_dir": tmp_path / "raw"}


def judge(project, name, verdicts, ambiguous=False, evidence=COUNT):
    """Write the files of one judge: a verdict for every candidate, as an agent would."""
    by_question = {}
    for unit in candidates("mini", **{key: project[key] for key in ("logs", "benchmark_dir", "runs_dir", "raw_dir")}):
        said = {"id": unit["candidate"], "verdict": verdicts[unit["candidate"]], "reason": f"Checked {unit['candidate']} against the data.", "evidence": [evidence]}
        by_question.setdefault(unit["qid"], []).append(said)
    folder = project["analysis_dir"] / "semantic" / "mini" / name
    folder.mkdir(parents=True, exist_ok=True)
    for qid, said in by_question.items():
        (folder / f"{qid}.json").write_text(json.dumps({"qid": qid, "readings": ["The plain reading."], "ambiguous": ambiguous, "verdicts": said}), encoding="utf-8")


def ids(project):
    """The candidate of the gold SQL of M1, the other candidate of M1, and the one of M2."""
    units = {(unit["qid"], unit["gold"]): unit["candidate"] for unit in candidates("mini", **{key: value for key, value in project.items() if key != "analysis_dir"})}
    return units["M1", True], units["M1", False], units["M2", True]


def test_statements_with_the_same_result_form_one_candidate(project):
    folders = {key: value for key, value in project.items() if key != "analysis_dir"}
    units = candidates("mini", **folders)
    assert [unit["qid"] for unit in units] == ["M1", "M1", "M2"] and sorted(unit["candidate"] for unit in units) == ["M1-1", "M1-2", "M2-1"]
    with_gold = next(unit for unit in units if unit["qid"] == "M1" and unit["gold"])
    # The gold SQL and the statement that returns the same rows are one candidate, with the run that sent it
    assert sorted(with_gold["statements"]) == sorted([GOLD, SAME]) and with_gold["runs"] == [("mini", "en", "single")] and with_gold["rows"] == 1
    other = next(unit for unit in units if unit["qid"] == "M1" and not unit["gold"])
    assert (other["statements"], other["runs"], other["shown"]) == ([OTHER], [("mini", "ur", "single")], "Rows: 2\nname\nshirt\ncap")
    # The statement that failed is in no candidate, and the grouping is the same every time
    assert not any("colour" in text for unit in units for text in unit["statements"]) and candidates("mini", **folders) == units


def test_packets_are_blind_written_once_and_checked_against_the_logs(project):
    packets("mini", **project)
    folder = project["analysis_dir"] / "semantic" / "mini"
    assert (folder / "brief.md").read_text(encoding="utf-8") == BRIEF and len(BRIEF_ID) == 12
    # The task holds the steps and limits of an agent, and the brief with its fingerprint stays the one of the pilot
    assert (folder / "task.md").read_text(encoding="utf-8") == TASK and "brief.md" in TASK and BRIEF_ID == "1bde86b71ce4"
    packet = json.loads((folder / "packets" / "M1.json").read_text(encoding="utf-8"))
    assert set(packet) == {"qid", "db_id", "question", "schema", "candidates"} and "CREATE TABLE items" in packet["schema"]
    assert all(set(shown) == {"id", "statements", "more_statements", "result"} for shown in packet["candidates"])
    # Nothing in a packet tells the gold SQL, a mode, a language or a log apart
    text = (folder / "packets" / "M1.json").read_text(encoding="utf-8").lower()
    assert not any(word in text for word in ("gold", "single", "correction", "mini", '"en"', '"ur"', "runs"))

    # A second call changes nothing, and a packet that no longer matches the logs is reported
    before = (folder / "packets" / "M1.json").stat().st_mtime_ns
    packets("mini", **project)
    assert (folder / "packets" / "M1.json").stat().st_mtime_ns == before
    (folder / "packets" / "M2.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="M2.json no longer matches"):
        packets("mini", **project)


def test_two_judges_give_the_automated_verdict_and_the_evidence_is_run_again(project):
    gold, other, count = ids(project)
    assert list(judgements("mini", **project)["verdict"]) == ["", "", ""]
    judge(project, "judge1", {gold: "correct", other: "incorrect", count: "correct"})
    # With one judge every candidate is still open
    assert list(judgements("mini", **project)["verdict"]) == ["", "", ""] and not (project["analysis_dir"] / "semantic_review_mini.csv").exists()
    judge(project, "judge2", {gold: "correct", other: "correct", count: "correct"}, ambiguous=True)
    table = judgements("mini", **project).set_index("candidate")
    # Equal verdicts stand, different ones leave the answer uncertain
    assert table["verdict"].to_dict() == {gold: "correct", other: "uncertain", count: "correct"}
    assert table.loc[gold, "judge1_evidence"] == "SELECT count(*) FROM items => Rows: 1 || count(*) || 2" and table.loc[gold, "judge1_reason"] == f"Checked {gold} against the data."
    # A question is ambiguous only when both judges say so
    assert not table["ambiguous"].any() and table["judge2_ambiguous"].all() and bool(table.loc[gold, "gold"]) and table.loc[other, "runs"] == 1

    # Evidence that does not run makes the verdict of that judge uncertain
    judge(project, "judge2", {gold: "correct", other: "incorrect", count: "correct"}, ambiguous=True, evidence="SELECT colour FROM items")
    broken = judgements("mini", **project).set_index("candidate")
    assert set(broken["judge2_verdict"]) == {"uncertain"} and set(broken["verdict"]) == {"uncertain"} and "Error: no such column" in broken.loc[gold, "judge2_evidence"]


@pytest.mark.parametrize("change", [{"verdict": "maybe"}, {"reason": " "}, {"evidence": []}, {"evidence": [{"sql": COUNT}]}, {"id": "M2-9"}])
def test_a_judgement_that_breaks_the_format_is_refused(project, change):
    gold, other, count = ids(project)
    for name in JUDGES:
        judge(project, name, {gold: "correct", other: "incorrect", count: "correct"})
    path = project["analysis_dir"] / "semantic" / "mini" / "judge1" / "M2.json"
    said = json.loads(path.read_text(encoding="utf-8"))
    said["verdicts"][0] |= change
    path.write_text(json.dumps(said), encoding="utf-8")
    with pytest.raises(ValueError, match="judge1/M2.json needs one verdict"):
        judgements("mini", **project)


def test_the_review_sheet_is_written_once_and_only_the_owner_validates(project):
    gold, other, count = ids(project)
    for name in JUDGES:
        judge(project, name, {gold: "correct", other: "incorrect", count: "correct"})
    table = judgements("mini", **project)
    path = project["analysis_dir"] / "semantic_review_mini.csv"
    sheet = read_sheet(path)
    # The sheet shows the evidence, does not mark the gold SQL and suggests nothing to the owner
    assert list(sheet["candidate"]) == list(table["candidate"]) and "gold" not in sheet.columns and (sheet[OWNER] == "").all().all()
    # With three results all of them are in the sample the owner validates first
    assert list(sheet["sample"]) == ["yes", "yes", "yes"] and table["sample"].all()
    assert (table["owner_verdict"] == "").all() and {"judge1_evidence", "judge2_reason", "statements", "result", "verdict"} <= set(sheet.columns)

    # A row counts as validated only with one of the three words and a yes
    sheet.loc[sheet["candidate"] == other, OWNER] = ["Correct ", "yes", "all items is a fair reading"]
    sheet.loc[sheet["candidate"] == gold, OWNER] = ["incorrect", "", ""]
    sheet.loc[sheet["candidate"] == count, OWNER] = ["fine", "yes", ""]
    sheet.to_csv(path, index=False)
    again = judgements("mini", **project).set_index("candidate")
    assert again["owner_verdict"].to_dict() == {gold: "", other: "correct", count: ""} and again.loc[other, "note"] == "all items is a fair reading"
    # The automated verdict stays what the judges said, and the sheet is not written again
    assert again.loc[other, "verdict"] == "incorrect" and read_sheet(path).equals(sheet.astype(str))


def test_every_run_gets_both_metrics(project):
    gold, other, count = ids(project)
    for name in JUDGES:
        judge(project, name, {gold: "incorrect", other: "correct", count: "correct"})
    scores = semantic_scores("mini", results_dir=project["analysis_dir"].parent / "results", **project)
    assert len(scores) == len(RUNS) and list(scores["correct"]) == [right for *_, right in RUNS]
    # The run that matches the gold SQL is judged like every other, and the run without a result is incorrect
    assert list(scores["semantic"]) == ["incorrect", "correct", "incorrect", "correct", "correct"] and list(scores["candidate"]) == [gold, other, "", count, count]
    table = both_metrics(scores, ["qid"])
    assert table.loc["M1", ["runs", "uncertain", "validated"]].tolist() == [3, 0, 0]
    assert table["execution_accuracy"].round(3).tolist() == [0.333, 1.0] and table["semantic_accuracy"].round(3).tolist() == [0.333, 1.0]

    # An uncertain answer is not counted as right, and the upper bound shows what it could add
    judge(project, "judge2", {gold: "incorrect", other: "incorrect", count: "correct"})
    unsure = both_metrics(semantic_scores("mini", results_dir=project["analysis_dir"].parent / "results", **project), ["qid"])
    assert unsure.loc["M1", ["semantic_accuracy", "uncertain"]].tolist() == [0.0, 1] and round(unsure.loc["M1", "semantic_upper"], 3) == 0.333


def test_main_reports_what_is_missing_then_writes_the_result_file(project, capsys):
    folders = {key: value for key, value in project.items() if key != "logs"}
    results = project["analysis_dir"].parent / "results"
    gold, other, count = ids(project)
    # The command reads its logs from the list of the module, so the test names its split there
    from text2sql import semantic

    semantic.SEMANTIC_LOGS["mini"] = ("mini",)
    try:
        main(["mini"], results_dir=results, **folders)
        assert "questions judged: {'judge1': 0, 'judge2': 0}" in capsys.readouterr().out and not (results / "semantic_mini.csv").exists()
        for name in JUDGES:
            judge(project, name, {gold: "correct", other: "incorrect", count: "correct"})
        main(["mini"], results_dir=results, **folders)
        assert "Wrote semantic_mini.csv with 5 runs. Validated by the owner: 0 of 3 candidates, 0 of the 3 in the sample." in capsys.readouterr().out
        assert list(pd.read_csv(results / "semantic_mini.csv")["semantic"]) == ["correct", "incorrect", "incorrect", "correct", "correct"]
    finally:
        del semantic.SEMANTIC_LOGS["mini"]


def test_the_query_command_reads_and_never_writes(project, capsys, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("SELECT name FROM items ORDER BY price"))
    main(["query", "shop"], raw_dir=project["raw_dir"])
    assert capsys.readouterr().out == "Rows: 2\nname\ncap\nshirt\n"
    monkeypatch.setattr("sys.stdin", io.StringIO("DELETE FROM items"))
    main(["query", "shop"], raw_dir=project["raw_dir"])
    assert capsys.readouterr().out.startswith("Blocked: Only read-only SELECT statements are allowed.")


def test_planned_tests_and_agreement_use_the_semantic_verdict():
    modes, rows = ("single", "correction", "reflexion", "verified", "verified_reflexion"), []
    for number in range(12):
        for language in ("en", "ur"):
            for place, mode in enumerate(modes):
                right = (number + place + (language == "ur")) % 4 != 0
                # One answer in six is uncertain, the rest follow the gold match here
                unsure = right and (number + place) % 6 == 0
                rows.append({"qid": f"Q{number:02d}", "language": language, "mode": mode, "correct": right, "semantic": "uncertain" if unsure else "correct" if right else "incorrect"})
    scores = pd.DataFrame(rows)
    table = planned_tests(scores)
    assert table["family"].value_counts().to_dict() == {"spec 06": 12, "spec 05": 11} and table["p"].between(0, 1).all()
    # With uncertain counted as right the outcome is the gold match here, so the tests are the ones of specs 05 and 06
    same = planned_tests(scores, uncertain_right=True).drop(columns="family")
    first = scores[scores["mode"].isin(modes[:3])]
    assert same.equals(pd.concat([comparisons(first), comparisons(scores, **VERIFIER_TESTS)], ignore_index=True)) and not table.drop(columns="family").equals(same)

    verdicts = pd.DataFrame({"judge1_verdict": ["correct"] * 6 + ["incorrect"] * 2, "judge2_verdict": ["correct"] * 5 + ["incorrect"] * 3})
    said = agreement(verdicts)
    # 7 of 8 equal, and by chance 0.75 * 0.625 + 0.25 * 0.375 = 0.5625
    assert (said["results"], said["same verdict"], said["share"]) == (8, 7, 0.875) and round(said["kappa"], 4) == round((0.875 - 0.5625) / (1 - 0.5625), 4)
    assert agreement(verdicts.assign(judge2_verdict=verdicts["judge1_verdict"]))["kappa"] == 1.0


class FakeBatches:
    """Stands in for the Message Batches API: every judge first sends one query, then the answer it is given."""

    def __init__(self, answers):
        self.answers, self.sent = answers, []

    def create(self, requests):
        self.sent.append(requests)
        return SimpleNamespace(id=f"batch{len(self.sent)}")

    def retrieve(self, batch_id):
        return SimpleNamespace(processing_status="ended")

    def results(self, batch_id):
        for request in self.sent[-1]:
            first = len(request["params"]["messages"]) == 1
            call = {"type": "tool_use", "id": "call1", "name": "query", "input": {"sql": COUNT}}
            content = [{"type": "thinking", "thinking": "", "signature": "s"}, call] if first else [{"type": "text", "text": self.answers[request["custom_id"]]}]
            message = {"content": content, "stop_reason": "tool_use" if first else "end_turn", "usage": {"input_tokens": 1000, "output_tokens": 500}}
            yield SimpleNamespace(to_dict=lambda custom_id=request["custom_id"], message=message: {"custom_id": custom_id, "result": {"type": "succeeded", "message": message}})


def answer(qid, candidates_of, verdict="correct"):
    """The JSON an API judge replies with."""
    return json.dumps({"qid": qid, "readings": ["The plain reading."], "ambiguous": False, "verdicts": [{"id": candidate, "verdict": verdict, "reason": "Checked against the data.", "evidence": [COUNT]} for candidate in candidates_of]})


def test_api_judges_fill_only_open_judgements_and_log_every_answer(project):
    gold, other, count = ids(project)
    judge(project, "judge1", {gold: "correct", other: "incorrect", count: "correct"})
    folder = project["analysis_dir"] / "semantic" / "mini"
    (folder / "judge2").mkdir()
    (folder / "judge2" / "M1.json").write_text((folder / "judge1" / "M1.json").read_text(encoding="utf-8"), encoding="utf-8")
    batches = FakeBatches({"judge2-M2": "```json\n" + answer("M2", [count]) + "\n```"})
    report = api_judge("mini", 5.0, client=SimpleNamespace(messages=SimpleNamespace(batches=batches)), wait=0, **project)
    # Only the one open judgement is asked: two requests, the query and the answer, each at the batch price
    assert (report["written"], report["refused"], report["open"], report["requests"]) == (["judge2-M2"], [], [], 2)
    assert report["spent"] == pytest.approx(2 * 0.5 * (8 * 1000 + 40 * 500) / 1_000_000)
    first, second = batches.sent
    assert [request["custom_id"] for request in first] == ["judge2-M2"] and first[0]["params"]["model"] == JUDGE_MODEL == JUDGE_REQUEST["model"]
    # The judge is sent the task, the frozen brief and the stored packet, and nothing about a source
    assert first[0]["params"]["system"][0]["text"] == API_TASK + "\n" + BRIEF and first[0]["params"]["messages"][0]["content"] == (folder / "packets" / "M2.json").read_text(encoding="utf-8")
    # The second request carries the first answer back unchanged, with the result of the query as the query command shows it
    turns = second[0]["params"]["messages"]
    assert turns[1]["content"][0]["signature"] == "s" and turns[2]["content"] == [{"type": "tool_result", "tool_use_id": "call1", "content": "Rows: 1\ncount(*)\n2"}]
    # The answer is stored without its code fence, and the program reads it like the file of an agent
    assert json.loads((folder / "judge2" / "M2.json").read_text(encoding="utf-8"))["verdicts"][0]["id"] == count
    assert list(judgements("mini", **project)["verdict"]) != [""] * 3 and (judgements("mini", **project)["verdict"] != "").all()
    lines = [json.loads(line) for line in (folder / "api" / "requests.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(line["judge"], line["qid"], line["round"], line["outcome"]) for line in lines] == [("judge2", "M2", 1, "queries"), ("judge2", "M2", 2, "written")]
    # Nothing is open now, so a second call sends no request
    assert api_judge("mini", 5.0, client=None, wait=0, **project)["requests"] == 0


def test_api_judges_stop_at_the_budget_and_keep_a_refused_answer(project):
    gold, other, count = ids(project)
    folder = project["analysis_dir"] / "semantic" / "mini"
    # No budget: nothing is sent and every judgement stays open
    batches = FakeBatches({})
    report = api_judge("mini", 0.0, client=SimpleNamespace(messages=SimpleNamespace(batches=batches)), wait=0, **project)
    assert batches.sent == [] and report["open"] == ["judge1-M1", "judge1-M2", "judge2-M1", "judge2-M2"] and not (folder / "judge1").exists()
    # An answer with a verdict missing is kept under refused and the question stays open. A folder beside the judges is filled on request
    batches = FakeBatches({"api_check-M1": answer("M1", [gold]), "api_check-M2": answer("M2", [count])})
    report = api_judge("mini", 5.0, questions=["M1", "M2"], judges=("api_check",), client=SimpleNamespace(messages=SimpleNamespace(batches=batches)), wait=0, **project)
    assert (report["written"], report["refused"], report["open"]) == (["api_check-M2"], ["api_check-M1"], [])
    assert [path.name for path in (folder / "refused").iterdir()] == ["api_check-M1-batch2.txt"] and not (folder / "api_check" / "M1.json").exists()
    # A folder that is no judge of the evaluation changes no verdict
    assert (judgements("mini", **project)["verdict"] == "").all()


def test_no_verdict_can_reach_the_agent():
    # The judges see the gold SQL, so nothing that writes SQL may read their module
    for module in (agent, checks, db):
        assert "semantic" not in Path(module.__file__).read_text(encoding="utf-8")


def test_real_pilot_judgements_are_complete_and_equal_the_result_file():
    if not (RAW_DIR / "dev.json").exists() or not (RESULTS_DIR / "semantic_pilot.csv").exists():
        pytest.skip("The Spider raw data or the pilot judgements of spec 12 are missing")
    table = judgements("pilot")
    # Both judges gave every candidate one of the three verdicts, with a reason and evidence that runs again
    for name in JUDGES:
        assert table[f"{name}_verdict"].isin(VERDICTS).all() and (table[f"{name}_reason"] != "").all()
        assert (table[f"{name}_evidence"] != "").all() and not table[f"{name}_evidence"].str.contains("=> Error:|=> Blocked:|=> Timeout:").any()
    # Each question has one candidate with the gold SQL, and the saved result file is what the judgements give
    assert (table.groupby("qid")["gold"].sum() == 1).all() and table["runs"].sum() == 360 and BRIEF_ID == "1bde86b71ce4"
    saved = pd.read_csv(RESULTS_DIR / "semantic_pilot.csv", keep_default_na=False)
    assert semantic_scores("pilot").astype(str).equals(saved.astype(str)) and (saved["candidate"] != "").all()


def test_real_test_set_judgements_are_complete_and_equal_the_result_file():
    if not (RAW_DIR / "dev.json").exists() or not (RESULTS_DIR / "semantic_test.csv").exists():
        pytest.skip("The Spider raw data or the test set judgements of spec 12 are missing")
    table = judgements("test")
    # Both judges gave every result of the 200 questions one of the three verdicts, with a reason and evidence
    for name in JUDGES:
        assert table[f"{name}_verdict"].isin(VERDICTS).all() and (table[f"{name}_reason"] != "").all() and (table[f"{name}_evidence"] != "").all()
    assert table["qid"].nunique() == 200 and (table.groupby("qid")["gold"].sum() == 1).all() and table["runs"].sum() == 2000 and int(table["sample"].sum()) == 40
    saved = pd.read_csv(RESULTS_DIR / "semantic_test.csv", keep_default_na=False)
    assert semantic_scores("test").astype(str).equals(saved.astype(str)) and (saved["candidate"] != "").all()
    # The log of the API names each judgement it wrote once, all from the judge model with the frozen brief
    lines = [json.loads(line) for line in (ANALYSIS_DIR / "semantic" / "test" / "api" / "requests.jsonl").read_text(encoding="utf-8").splitlines()]
    written = [(line["judge"], line["qid"]) for line in lines if line["outcome"] == "written"]
    assert len(written) == len(set(written)) and {line["model"] for line in lines} == {JUDGE_MODEL} and {line["brief"] for line in lines} == {BRIEF_ID}
    assert all((ANALYSIS_DIR / "semantic" / "test" / judge / f"{qid}.json").exists() for judge, qid in written)
