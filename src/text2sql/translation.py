"""Spec 02: Roman Urdu questions, from the frozen drafts through human review to the benchmark files."""

import hashlib
import json
import random
import re

import pandas as pd

from text2sql.config import BENCHMARK_DIR, LEVELS, SECOND_CHECK_PER_LEVEL, SEED, TRANSLATION_DIR
from text2sql.selection import QUESTION_COLUMNS

DRAFT_MODEL = "claude-fable-5-2"
# Quoted text and numbers are database values, so a translation must copy them unchanged
PROTECTED = re.compile(r"\"[^\"]+\"|(?<![A-Za-z0-9])'[^']+'(?![A-Za-z0-9])|\d+(?:\.\d+)?")
SHEET_COLUMNS = {
    "review_owner.csv": ["final_ur", "reviewed", "note"],
    "review_second.csv": ["checked_ur", "meaning_ok", "natural", "suggestion"],
}
CSV_FORMAT = {"index": False, "lineterminator": "\n", "encoding": "utf-8"}


def translation_problems(english, urdu):
    """List the automatic checks one Roman Urdu question fails. An empty list means it is fine."""
    if not urdu.strip():
        return ["empty"]
    problems = []
    if not (urdu.isascii() and urdu.isprintable()):
        problems.append("not plain ASCII")
    if sorted(PROTECTED.findall(english)) != sorted(PROTECTED.findall(urdu)):
        problems.append("quoted values or numbers differ from the English")
    return problems


def read_sheet(path):
    """Read a CSV as text, accepting the separator and byte order mark Excel may save."""
    return pd.read_csv(path, sep=None, engine="python", dtype=str, keep_default_na=False, encoding="utf-8-sig", encoding_errors="replace")


def review_table(translation_dir=TRANSLATION_DIR, benchmark_dir=BENCHMARK_DIR):
    """One row per question: English, draft, the owner's final text and the second speaker's answers."""
    table = pd.concat([pd.read_csv(benchmark_dir / f"{split}_en.csv") for split in ("test", "pilot")], ignore_index=True)
    table = table.merge(read_sheet(translation_dir / "draft_ur.csv"), on="qid", how="left", validate="one_to_one")
    for name, columns in SHEET_COLUMNS.items():
        path = translation_dir / name
        sheet = read_sheet(path)[["qid", *columns]] if path.exists() else pd.DataFrame(columns=["qid", *columns])
        table = table.merge(sheet, on="qid", how="left", validate="one_to_one")

    filled = ["draft_ur", *SHEET_COLUMNS["review_owner.csv"], *SHEET_COLUMNS["review_second.csv"]]
    table[filled] = table[filled].fillna("").astype(str).apply(lambda column: column.str.strip())
    for column in ("reviewed", "meaning_ok", "natural"):
        table[column] = table[column].str.lower()
    table["reviewed"] = table["reviewed"] == "yes"
    table["edited"] = table["final_ur"] != table["draft_ur"]
    table["problems"] = [", ".join(translation_problems(english, urdu)) for english, urdu in zip(table["question"], table["final_ur"])]
    return table


def second_sample(table, seed=SEED, per_level=SECOND_CHECK_PER_LEVEL):
    """Draw the test questions for the second speaker, the same number from every level."""
    rng = random.Random(seed)
    test = table[table["qid"].str.startswith("T")]
    picked = [qid for level in LEVELS for qid in rng.sample(sorted(test.loc[test["difficulty"] == level, "qid"]), per_level)]
    return test[test["qid"].isin(picked)]


def urdu_tables(table):
    """Roman Urdu twins of the English benchmark files: same rows and columns, question replaced."""
    final = table.assign(question=table["final_ur"])[QUESTION_COLUMNS]
    return {f"{split}_ur.csv": final[final["qid"].str.startswith(split[0].upper())].reset_index(drop=True) for split in ("test", "pilot")}


def main(translation_dir=TRANSLATION_DIR, benchmark_dir=BENCHMARK_DIR, per_level=SECOND_CHECK_PER_LEVEL):
    """Do the next step of the review that is possible and report how far it is."""
    owner_path, second_path = translation_dir / "review_owner.csv", translation_dir / "review_second.csv"
    table = review_table(translation_dir, benchmark_dir)
    if not owner_path.exists():
        # A review sheet holds human work, so it is written once and never overwritten
        sheet = table.assign(question_en=table["question"], final_ur=table["draft_ur"], reviewed="", note="")
        sheet[["qid", "db_id", "question_en", *SHEET_COLUMNS[owner_path.name]]].to_csv(owner_path, **CSV_FORMAT)
        table = review_table(translation_dir, benchmark_dir)

    print(f"Owner review: {table['reviewed'].sum()} of {len(table)} rows marked yes, {table['edited'].sum()} changed from the draft.")
    failing = table.loc[table["problems"] != "", ["qid", "problems"]]
    if len(failing):
        print("Rows that fail the automatic checks:", failing.to_string(index=False), sep="\n")
    if len(failing) or not table["reviewed"].all():
        print(f"Next: finish {owner_path.name}, then run this command again.")
        return

    if not second_path.exists():
        sample = second_sample(table, per_level=per_level)
        sheet = sample.assign(question_en=sample["question"], checked_ur=sample["final_ur"], meaning_ok="", natural="", suggestion="")
        sheet[["qid", "db_id", "question_en", *SHEET_COLUMNS[second_path.name]]].to_csv(second_path, **CSV_FORMAT)
        table = review_table(translation_dir, benchmark_dir)
    checked = table[table["checked_ur"] != ""]
    answered = checked["meaning_ok"].isin(["yes", "no"]) & checked["natural"].isin(["yes", "no"])
    print(f"Second check: {answered.sum()} of {len(checked)} rows answered.")

    tables = urdu_tables(table)
    if not answered.all():
        # The test file is held back until the second speaker has checked the sample
        del tables["test_ur.csv"]
    for name, frame in tables.items():
        frame.to_csv(benchmark_dir / name, **CSV_FORMAT)
    print(f"Wrote {' and '.join(tables)}.")
    if not answered.all():
        print(f"Next: have {second_path.name} filled in, then run this command again.")
        return

    manifest = {
        "spec": "specs/02_translation.md",
        "draft": {"model": DRAFT_MODEL, "sha256": hashlib.sha256((translation_dir / "draft_ur.csv").read_bytes()).hexdigest()},
        "questions": len(table),
        "changed_from_draft": int(table["edited"].sum()),
        "second_check": {
            "questions": len(checked),
            "meaning_ok": int((checked["meaning_ok"] == "yes").sum()),
            "natural": int((checked["natural"] == "yes").sum()),
        },
    }
    manifest_text = json.dumps(manifest, indent=2) + "\n"
    (benchmark_dir / "translation_manifest.json").write_text(manifest_text, encoding="utf-8", newline="\n")
    print(f"Wrote translation_manifest.json. Meaning kept in {manifest['second_check']['meaning_ok']} of {len(checked)} sampled questions.")


if __name__ == "__main__":
    main()
