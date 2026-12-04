"""Tests for the Roman Urdu translation of spec 02."""

import json

import pandas as pd
import pytest

from text2sql.config import BENCHMARK_DIR, LEVELS, SECOND_CHECK_PER_LEVEL
from text2sql.translation import main, read_sheet, review_table, second_sample, translation_problems, urdu_tables


def make_project(folder, per_level=2):
    """Tiny fake project: an English test and pilot file plus one draft per question."""
    benchmark, translation = folder / "benchmark", folder / "translation"
    benchmark.mkdir()
    translation.mkdir()
    for split, prefix, count in (("test", "T", per_level * len(LEVELS)), ("pilot", "P", len(LEVELS))):
        rows = [
            {
                "qid": f"{prefix}{number:03d}",
                "dev_index": number,
                "db_id": "shop",
                "difficulty": LEVELS[number % len(LEVELS)],
                "question": f'Which {split} items cost more than {number} in "Lahore, Punjab"?',
                "gold_sql": f"SELECT name FROM items WHERE price > {number}",
                "gold_rows": 1,
            }
            for number in range(1, count + 1)
        ]
        pd.DataFrame(rows).to_csv(benchmark / f"{split}_en.csv", index=False)
    english = pd.concat([pd.read_csv(benchmark / f"{split}_en.csv") for split in ("test", "pilot")])
    numbers = english["question"].str.extract(r"than (\d+)")[0]
    drafts = pd.DataFrame({"qid": english["qid"], "draft_ur": 'Kaun se items "Lahore, Punjab" mein ' + numbers + " se mehnge hain?"})
    drafts.to_csv(translation / "draft_ur.csv", index=False)
    return translation, benchmark


def fill(path, **columns):
    """Type the same answers into every row of a review sheet, the way a reviewer would."""
    read_sheet(path).assign(**columns).to_csv(path, index=False)


@pytest.mark.parametrize(
    "english, urdu, expected",
    [
        ("How many flights does airline 'JetBlue Airways' have?", "Airline 'JetBlue Airways' ki kitni flights hain?", []),
        ("Show the teacher's name for students older than 30.", "30 se zyada umar ke students ke teacher ka naam dikhayein.", []),
        ("How many flights does airline 'JetBlue Airways' have?", "Airline JetBlue Airways ki kitni flights hain?", ["quoted values or numbers differ from the English"]),
        ('What are flight numbers from City "Aberdeen "?', 'City "Aberdeen" ke flight numbers kya hain?', ["quoted values or numbers differ from the English"]),
        ("How many visitors below age 30 are there?", "3 se kam umar ke kitne visitors hain?", ["quoted values or numbers differ from the English"]),
        ("How many players are there?", "کتنے players ہیں؟", ["not plain ASCII"]),
        ("How many players are there?", "Kitne players hain " + chr(8212) + " batayein?", ["not plain ASCII"]),
        ("How many players are there?", "   ", ["empty"]),
    ],
)
def test_translation_problems(english, urdu, expected):
    assert translation_problems(english, urdu) == expected


def test_every_question_has_a_clean_draft():
    table = review_table()
    assert len(table) == 220 and table["qid"].is_unique
    failed = {row.qid: translation_problems(row.question, row.draft_ur) for row in table.itertuples()}
    assert not {qid: problems for qid, problems in failed.items() if problems}


def test_review_runs_in_stages_and_never_overwrites_a_sheet(tmp_path):
    translation, benchmark = make_project(tmp_path)
    owner, second = translation / "review_owner.csv", translation / "review_second.csv"

    main(translation, benchmark, per_level=1)
    assert len(read_sheet(owner)) == 12 and not second.exists() and not (benchmark / "pilot_ur.csv").exists()

    # One corrected row and one row where the reviewer dropped the number by mistake
    sheet = read_sheet(owner).assign(reviewed="yes")
    sheet.loc[0, ["final_ur", "note"]] = ['Kaun si cheezein "Lahore, Punjab" mein 1 se mehngi hain?', "items is cheezein"]
    sheet.loc[1, "final_ur"] = 'Kaun se items "Lahore, Punjab" mein mehnge hain?'
    sheet.to_csv(owner, index=False)
    main(translation, benchmark, per_level=1)
    assert read_sheet(owner).equals(sheet)
    assert not second.exists() and not (benchmark / "pilot_ur.csv").exists()

    sheet.loc[1, "final_ur"] = 'Kaun se items "Lahore, Punjab" mein 2 se mehnge hain?'
    sheet.to_csv(owner, index=False)
    main(translation, benchmark, per_level=1)
    sample = read_sheet(second)
    assert len(sample) == len(LEVELS) and sample["qid"].str.startswith("T").all()
    assert (benchmark / "pilot_ur.csv").exists() and not (benchmark / "test_ur.csv").exists()

    fill(second, meaning_ok="Yes", natural="no")
    main(translation, benchmark, per_level=1)
    urdu, english = pd.read_csv(benchmark / "test_ur.csv"), pd.read_csv(benchmark / "test_en.csv")
    pd.testing.assert_frame_equal(urdu.drop(columns="question"), english.drop(columns="question"))
    assert urdu.loc[0, "question"] == sheet.loc[0, "final_ur"]
    manifest = json.loads((benchmark / "translation_manifest.json").read_text(encoding="utf-8"))
    assert manifest["changed_from_draft"] == 1
    assert manifest["second_check"] == {"questions": 4, "meaning_ok": 4, "natural": 0}


def test_sheets_saved_by_excel_are_read(tmp_path):
    translation, benchmark = make_project(tmp_path)
    main(translation, benchmark)
    owner = translation / "review_owner.csv"
    read_sheet(owner).assign(reviewed=" YES ").to_csv(owner, index=False, sep=";", encoding="utf-8-sig", lineterminator="\r\n")
    table = review_table(translation, benchmark)
    assert table["reviewed"].all() and not table["edited"].any() and (table["problems"] == "").all()


def test_second_check_sample_is_balanced_and_fixed():
    table = review_table()
    sample = second_sample(table)
    assert sample["difficulty"].value_counts().to_dict() == dict.fromkeys(LEVELS, SECOND_CHECK_PER_LEVEL)
    assert sample["qid"].str.startswith("T").all()
    assert list(sample["qid"]) == list(second_sample(table)["qid"])


def test_rerun_reproduces_the_released_files():
    tables = urdu_tables(review_table())
    released = [name for name in tables if (BENCHMARK_DIR / name).exists()]
    if not released:
        pytest.skip("No Roman Urdu file is released yet, the human review is still open")
    for name in released:
        assert tables[name].to_csv(index=False, lineterminator="\n") == (BENCHMARK_DIR / name).read_text(encoding="utf-8")
