"""Tests for the Spider download and the official difficulty rule."""

import hashlib
import json
import zipfile

import pytest

from text2sql.spider import PUBLISHED_COUNTS, download_spider, hardness

COLUMN = [0, 1, False]
CONDITION = [False, 2, [0, COLUMN, None], 1.0, None]
ORDER = ["asc", [[0, COLUMN, None]]]
BASE = {
    "from": {"table_units": [["table_unit", 0]], "conds": []},
    "select": [False, [[0, [0, COLUMN, None]]]],
    "where": [],
    "groupBy": [],
    "having": [],
    "orderBy": [],
    "limit": None,
    "intersect": None,
    "union": None,
    "except": None,
}


@pytest.mark.parametrize(
    "changes, level",
    [
        ({}, "easy"),
        ({"where": [CONDITION], "orderBy": ORDER}, "medium"),
        ({"where": [CONDITION], "groupBy": [COLUMN], "orderBy": ORDER}, "hard"),
        ({"intersect": BASE}, "hard"),
        ({"where": [CONDITION], "groupBy": [COLUMN], "orderBy": ORDER, "limit": 1}, "extra"),
    ],
)
def test_hardness_follows_the_official_rule(changes, level):
    assert hardness({**BASE, **changes}) == level


def test_dev_set_matches_published_counts(real_selection):
    assert len(real_selection) == 1034
    assert real_selection["db_id"].nunique() == 20
    assert real_selection["difficulty"].value_counts().to_dict() == PUBLISHED_COUNTS


def test_download_verifies_checksum_and_unpacks_only_dev_files(tmp_path):
    source = tmp_path / "source.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("spider_data/dev.json", json.dumps([{"db_id": "shop"}]))
        archive.writestr("spider_data/tables.json", "[]")
        archive.writestr("spider_data/database/shop/shop.sqlite", b"dev database")
        archive.writestr("spider_data/database/other/other.sqlite", b"not a dev database")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()

    with pytest.raises(ValueError):
        download_spider(tmp_path / "bad", url=source.as_uri(), sha256="wrong")

    raw = download_spider(tmp_path / "raw", url=source.as_uri(), sha256=digest)
    assert (raw / "dev.json").exists()
    assert (raw / "database" / "shop" / "shop.sqlite").read_bytes() == b"dev database"
    assert not (raw / "database" / "other").exists()
