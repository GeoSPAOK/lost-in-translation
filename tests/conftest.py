"""Fixtures shared by the test suite."""

import pytest

from text2sql.config import RAW_DIR
from text2sql.selection import build_pool, select_questions


@pytest.fixture(scope="session")
def real_selection():
    """Selection rebuilt from the raw Spider files, skipped when they are missing."""
    if not (RAW_DIR / "dev.json").exists():
        pytest.skip("Spider raw data is missing, run: python -m text2sql.selection")
    return select_questions(build_pool())
