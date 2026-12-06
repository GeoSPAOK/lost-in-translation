"""Spec 09: spelling variants. Twenty Roman Urdu questions are rewritten in another common spelling and reviewed by the owner."""

import argparse

import pandas as pd

from text2sql.agent import run_benchmark
from text2sql.config import BENCHMARK_DIR, TRANSLATION_DIR
from text2sql.selection import QUESTION_COLUMNS
from text2sql.translation import CSV_FORMAT, read_sheet, second_sample, translation_problems

VARIANTS_PER_LEVEL = 5
MIN_CHANGED_WORDS = 2
# The two spellings run side by side as two languages of one split, so each keeps a memory of its own
SPELLINGS = {"ur": "original spelling", "urv": "variant spelling"}


def variant_problems(english, original, variant):
    """List the automatic checks one spelling variant fails. An empty list means it is fine."""
    problems = translation_problems(english, variant)
    old, new = original.split(), variant.split()
    if not new:
        return problems
    if len(old) != len(new):
        problems.append("number of words differs from the original")
    elif sum(first != second for first, second in zip(old, new)) < MIN_CHANGED_WORDS:
        problems.append(f"fewer than {MIN_CHANGED_WORDS} words changed")
    return problems


def variant_table(translation_dir=TRANSLATION_DIR, benchmark_dir=BENCHMARK_DIR, per_level=VARIANTS_PER_LEVEL):
    """One row per sampled question: English, the reviewed Roman Urdu, the drafted variant and the owner's final variant."""
    english, urdu = (pd.read_csv(benchmark_dir / f"test_{language}.csv") for language in ("en", "ur"))
    # The same draw as for the second speaker of spec 02: the same number of questions from every level
    table = second_sample(urdu, per_level=per_level).rename(columns={"question": "original_ur"}).merge(english[["qid", "question"]], on="qid", validate="one_to_one")
    for name, columns in (("draft_variants.csv", ["draft_variant"]), ("review_variants.csv", ["variant_ur", "reviewed", "note"])):
        path = translation_dir / name
        sheet = read_sheet(path)[["qid", *columns]] if path.exists() else pd.DataFrame(columns=["qid", *columns])
        table = table.merge(sheet, on="qid", how="left", validate="one_to_one")
    filled = ["draft_variant", "variant_ur", "reviewed", "note"]
    table[filled] = table[filled].fillna("").astype(str).apply(lambda column: column.str.strip())
    table["reviewed"] = table["reviewed"].str.lower() == "yes"
    table["problems"] = [", ".join(variant_problems(*texts)) for texts in zip(table["question"], table["original_ur"], table["variant_ur"])]
    return table


def main(translation_dir=TRANSLATION_DIR, benchmark_dir=BENCHMARK_DIR, per_level=VARIANTS_PER_LEVEL, run=False, **options):
    """Do the next step that is possible: the review sheet, then the benchmark files, then the paid runs if asked."""
    sheet_path = translation_dir / "review_variants.csv"
    table = variant_table(translation_dir, benchmark_dir, per_level)
    if not sheet_path.exists():
        if (table["draft_variant"] == "").any():
            print(f"Next: draft_variants.csv must hold one drafted variant for each of the {len(table)} sampled questions.")
            return
        # A review sheet holds human work, so it is written once and never overwritten
        sheet = table.assign(question_en=table["question"], variant_ur=table["draft_variant"], reviewed="", note="")
        sheet[["qid", "db_id", "question_en", "original_ur", "variant_ur", "reviewed", "note"]].to_csv(sheet_path, **CSV_FORMAT)
        table = variant_table(translation_dir, benchmark_dir, per_level)

    print(f"Spelling variants: {table['reviewed'].sum()} of {len(table)} rows marked yes, {(table['variant_ur'] != table['draft_variant']).sum()} changed from the draft.")
    failing = table.loc[table["problems"] != "", ["qid", "problems"]]
    if len(failing):
        print("Rows that fail the automatic checks:", failing.to_string(index=False), sep="\n")
    if len(failing) or not table["reviewed"].all():
        print(f"Next: finish {sheet_path.name}, then run this command again.")
        return

    # Three files of one split: the English rows for the gold SQL, the reviewed spelling and the variant spelling
    texts = {"en": table["question"], "ur": table["original_ur"], "urv": table["variant_ur"]}
    for language, questions in texts.items():
        table.assign(question=questions)[QUESTION_COLUMNS].to_csv(benchmark_dir / f"variants_{language}.csv", **CSV_FORMAT)
    print(f"Wrote {', '.join(f'variants_{language}.csv' for language in texts)}.")
    if not run:
        print("Next: python -m text2sql.variants --run calls the paid API and skips every run that is already in the log, then python -m text2sql.evaluation variants scores the runs.")
        return
    run_benchmark("variants", languages=tuple(SPELLINGS), benchmark_dir=benchmark_dir, **options)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Spelling variants of spec 09: review step, and the runs when asked.")
    parser.add_argument("--run", action="store_true", help="run both spellings in all three modes, this calls the paid API")
    parser.add_argument("--budget", type=float, default=2.0, help="stop once the log has cost this many USD")
    main(**vars(parser.parse_args()))
