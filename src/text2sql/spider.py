"""Spider dev set: download, loading and the official difficulty rule."""

import hashlib
import json
import urllib.request
import zipfile

import pandas as pd

from text2sql.config import RAW_DIR, SPIDER_SHA256, SPIDER_URL

# Dev difficulty counts reported by the official Spider evaluation
PUBLISHED_COUNTS = {"easy": 248, "medium": 446, "hard": 174, "extra": 166}

# Position of LIKE in the operator list of the official Spider parser
LIKE = 9


def download_spider(raw_dir=RAW_DIR, url=SPIDER_URL, sha256=SPIDER_SHA256):
    """Download the Spider zip once, verify its checksum and unpack the dev files."""
    if (raw_dir / "dev.json").exists():
        return raw_dir
    raw_dir.mkdir(parents=True, exist_ok=True)
    zip_path = raw_dir / "spider_data.zip"
    if not zip_path.exists():
        print("Downloading Spider (about 200 MB), this can take several minutes...")
        urllib.request.urlretrieve(url, zip_path)
    with open(zip_path, "rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if digest != sha256:
        raise ValueError(f"Checksum mismatch for {zip_path}. Delete the file and run again.")

    with zipfile.ZipFile(zip_path) as archive:
        dev_name = next(name for name in archive.namelist() if name.endswith("/dev.json") and "__MACOSX" not in name)
        root = dev_name.removesuffix("dev.json")
        databases = sorted({entry["db_id"] for entry in json.loads(archive.read(dev_name))})
        # dev.json is written last so its presence marks a complete unpack
        members = [f"database/{db}/{db}.sqlite" for db in databases] + ["tables.json", "dev.json"]
        for member in members:
            target = raw_dir / member
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(root + member))
    return raw_dir


def database_path(db_id, raw_dir=RAW_DIR):
    """Path of the SQLite file of one Spider database."""
    return raw_dir / "database" / db_id / f"{db_id}.sqlite"


def hardness(sql):
    """Official Spider difficulty of one parsed query, ported from evaluation.py."""
    clauses = (sql["from"]["conds"], sql["where"], sql["having"])
    conditions = [unit for clause in clauses for unit in clause[::2]]
    joiners = [token for clause in clauses for token in clause[1::2]]

    # Component 1: main clauses, joins, OR and LIKE
    comp1 = sum([bool(sql["where"]), bool(sql["groupBy"]), bool(sql["orderBy"]), sql["limit"] is not None])
    comp1 += max(len(sql["from"]["table_units"]) - 1, 0)
    comp1 += joiners.count("or") + sum(unit[1] == LIKE for unit in conditions)

    # Component 2: nested queries and set operations
    comp2 = sum(isinstance(value, dict) for unit in conditions for value in unit[3:5])
    comp2 += sum(sql[key] is not None for key in ("intersect", "except", "union"))

    # Others: several aggregates, select columns, where conditions or group keys
    order_units = [column for unit in sql["orderBy"][1] for column in unit[1:3] if column] if sql["orderBy"] else []
    # The whole having list is scanned, joiners included, exactly as the official script does
    agg_units = sql["select"][1] + sql["where"][::2] + sql["groupBy"] + order_units + sql["having"]
    aggregates = sum(unit[0] != 0 for unit in agg_units)
    others = sum([aggregates > 1, len(sql["select"][1]) > 1, len(sql["where"]) > 1, len(sql["groupBy"]) > 1])

    if comp1 <= 1 and others == 0 and comp2 == 0:
        return "easy"
    if comp2 == 0 and ((others <= 2 and comp1 <= 1) or (comp1 <= 2 and others < 2)):
        return "medium"
    if comp2 == 0 and ((others > 2 and comp1 <= 2) or (2 < comp1 <= 3 and others <= 2)):
        return "hard"
    if comp1 <= 1 and others == 0 and comp2 <= 1:
        return "hard"
    return "extra"


def load_dev(raw_dir=RAW_DIR):
    """Load every Spider dev question with its official difficulty level."""
    entries = json.loads((raw_dir / "dev.json").read_text(encoding="utf-8"))
    rows = [
        {
            "dev_index": index,
            "db_id": entry["db_id"],
            "difficulty": hardness(entry["sql"]),
            "question": entry["question"].strip(),
            "gold_sql": entry["query"].strip(),
        }
        for index, entry in enumerate(entries)
    ]
    return pd.DataFrame(rows)
