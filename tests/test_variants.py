"""Tests for the spelling variants of spec 09. Everything runs on a small made-up project, without the API."""

import pandas as pd
import pytest

from text2sql import variants
from text2sql.agent import PROMPT_ID, read_runs
from text2sql.config import BENCHMARK_DIR, LEVELS, MODES, RESULTS_DIR, TRANSLATION_DIR
from text2sql.selection import QUESTION_COLUMNS
from text2sql.translation import read_sheet
from text2sql.variants import SPELLINGS, main, variant_problems, variant_table

ENGLISH = "How many teachers are older than 30?"
ORIGINAL = "30 se zyada umar ke kitne teachers hain?"


def make_project(folder, per_level=2):
    """Tiny fake project: the English and Roman Urdu test files and the two folders of a real one."""
    benchmark, translation = folder / "benchmark", folder / "translation"
    benchmark.mkdir()
    translation.mkdir()
    rows = [{"qid": f"T{number:03d}", "dev_index": number, "db_id": "school", "difficulty": LEVELS[number % len(LEVELS)], "gold_sql": f"SELECT count(*) FROM teachers WHERE age > {number}", "gold_rows": 1} for number in range(1, per_level * len(LEVELS) + 1)]
    for language, wording in (("en", "How many teachers are older than {}?"), ("ur", "{} se zyada umar ke kitne teachers hain?")):
        pd.DataFrame([{**row, "question": wording.format(row["dev_index"])} for row in rows])[QUESTION_COLUMNS].to_csv(benchmark / f"test_{language}.csv", index=False)
    return {"translation_dir": translation, "benchmark_dir": benchmark, "per_level": 1}


@pytest.mark.parametrize(
    "variant, expected",
    [
        ("30 se ziada umr kay kitnay teachers hen?", []),
        ("30 se ziada umar ke kitne teachers hain?", ["fewer than 2 words changed"]),
        ("30 se ziada umr walay kitnay teachers hen bataen?", ["number of words differs from the original"]),
        ("3 se ziada umr kay kitnay teachers hen?", ["quoted values or numbers differ from the English"]),
        ("", ["empty"]),
    ],
)
def test_variant_problems(variant, expected):
    assert variant_problems(ENGLISH, ORIGINAL, variant) == expected


def test_main_goes_from_the_drafts_through_the_review_to_the_benchmark_files(tmp_path, capsys, monkeypatch):
    folders = make_project(tmp_path)
    sheet_path = folders["translation_dir"] / "review_variants.csv"
    main(**folders)
    assert "draft_variants.csv must hold one drafted variant" in capsys.readouterr().out and not sheet_path.exists()

    sample = variant_table(**folders)
    assert len(sample) == len(LEVELS) and sample["difficulty"].nunique() == len(LEVELS)
    drafts = sample.assign(draft_variant=sample["original_ur"].str.replace("zyada umar ke kitne", "ziada umr kay kitnay"))
    drafts[["qid", "draft_variant"]].to_csv(folders["translation_dir"] / "draft_variants.csv", index=False)
    main(**folders)
    sheet = read_sheet(sheet_path)
    assert list(sheet["variant_ur"]) == list(drafts["draft_variant"]) and set(sheet["reviewed"]) == {""}
    assert "0 of 4 rows marked yes" in capsys.readouterr().out and not (folders["benchmark_dir"] / "variants_urv.csv").exists()

    # The owner changes one variant and breaks a number in another: the row is reported and no file is written
    sheet["reviewed"] = "yes"
    sheet.loc[0, "variant_ur"] = sheet.loc[0, "variant_ur"].replace("teachers hain", "teachers hen")
    sheet.loc[1, "variant_ur"] = "99 se ziada umr kay kitnay teachers hen?"
    sheet.to_csv(sheet_path, index=False)
    main(**folders)
    out = capsys.readouterr().out
    assert "4 of 4 rows marked yes, 2 changed from the draft" in out and "quoted values or numbers differ" in out
    assert read_sheet(sheet_path).equals(sheet) and not (folders["benchmark_dir"] / "variants_urv.csv").exists()

    sheet.loc[1, "variant_ur"] = drafts["draft_variant"].iloc[1]
    sheet.to_csv(sheet_path, index=False)
    calls = []
    monkeypatch.setattr(variants, "run_benchmark", lambda split, **options: calls.append((split, options)))
    main(**folders)
    files = {language: pd.read_csv(folders["benchmark_dir"] / f"variants_{language}.csv") for language in ("en", "ur", "urv")}
    assert all(list(frame.columns) == QUESTION_COLUMNS and list(frame["qid"]) == list(sample["qid"]) for frame in files.values())
    assert list(files["en"]["question"]) == list(sample["question"]) and list(files["ur"]["question"]) == list(sample["original_ur"])
    assert list(files["urv"]["question"]) == list(sheet["variant_ur"]) and files["urv"]["gold_sql"].equals(files["en"]["gold_sql"])
    # Without the run flag no request is sent. With it, both spellings run as the two languages of one split
    assert calls == [] and "--run calls the paid API" in capsys.readouterr().out
    main(**folders, run=True, budget=1.0)
    assert calls == [("variants", {"languages": tuple(SPELLINGS), "benchmark_dir": folders["benchmark_dir"], "budget": 1.0})]


def test_real_drafts_are_clean_spelling_variants():
    if not (TRANSLATION_DIR / "draft_variants.csv").exists():
        pytest.skip("The drafted variants of spec 09 are not written yet")
    table = variant_table()
    assert len(table) == 20 and table.groupby("difficulty").size().to_dict() == dict.fromkeys(sorted(LEVELS), 5)
    assert [variant_problems(*texts) for texts in zip(table["question"], table["original_ur"], table["draft_variant"])] == [[]] * 20
    # A variant never touches the frozen Roman Urdu benchmark
    assert list(table["original_ur"]) == list(pd.read_csv(BENCHMARK_DIR / "test_ur.csv").set_index("qid").loc[table["qid"], "question"])


def test_real_variant_log_holds_one_run_per_question_spelling_and_mode():
    runs = read_runs("variants")
    if not runs:
        pytest.skip("The variant runs of spec 09 are not made yet")
    asked = {(language, qid): text for language in SPELLINGS for qid, text in pd.read_csv(BENCHMARK_DIR / f"variants_{language}.csv")[["qid", "question"]].to_numpy()}
    assert len(runs) == 120 and {(run["language"], run["qid"], run["mode"]) for run in runs} == {(*key, mode) for key in asked for mode in MODES}
    # The log was made with the frozen prompt, and every run was asked the text of its spelling
    assert {run["prompt"] for run in runs} == {PROMPT_ID} and all(run["question"] == asked[run["language"], run["qid"]] for run in runs)
    scores = pd.read_csv(RESULTS_DIR / "variants_scores.csv")
    assert scores[["qid", "language", "mode"]].to_numpy().tolist() == [[run["qid"], run["language"], run["mode"]] for run in runs]
