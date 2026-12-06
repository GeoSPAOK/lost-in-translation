"""Paths and fixed settings shared by every step of the project."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "spider"
BENCHMARK_DIR = ROOT / "data" / "benchmark"
TRANSLATION_DIR = ROOT / "data" / "translation"
RUNS_DIR = ROOT / "data" / "runs"
RESULTS_DIR = ROOT / "data" / "results"
ANALYSIS_DIR = ROOT / "data" / "analysis"
DEMO_DIR = ROOT / "data" / "demo"
FIGURE_DIR = ROOT / "reports" / "figures"

# Official Spider download, linked from https://yale-lily.github.io/spider
SPIDER_URL = "https://drive.usercontent.google.com/download?id=1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J&export=download&confirm=t"
SPIDER_SHA256 = "00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b"

SEED = 42
LEVELS = ("easy", "medium", "hard", "extra")
TEST_PER_LEVEL = 50
PILOT_PER_LEVEL = 5
SECOND_CHECK_PER_LEVEL = 13

# SQL tool limits. The slowest gold query takes about 1 second, the largest gold result has 20,662 rows
QUERY_TIMEOUT_S = 10.0
# Limit when a logged statement is run again offline. No logged attempt hit the limit above, so a slow machine must not turn one into a timeout
REPLAY_TIMEOUT_S = 120.0
MAX_ROWS = 100_000
MAX_VALUE_BYTES = 1_000_000
SHOWN_ROWS = 5
SHOWN_CELL_CHARS = 80

# Model settings, the same in every experimental condition
MODEL = "claude-sonnet-5-5"
EFFORT = "high"
MAX_TOKENS = 16_000
# List price of the model in USD per million tokens
PRICE_INPUT = 2.00
PRICE_OUTPUT = 10.00
# Spec 07: input and output price of every model that may answer a request, the verifier model included
PRICES = {MODEL: (PRICE_INPUT, PRICE_OUTPUT), "claude-opus-5-5": (4.00, 20.00)}

LANGUAGES = {"en": "English", "ur": "Roman Urdu"}
# Attempts allowed per question in each mode
MODES = {"single": 1, "correction": 3, "reflexion": 3}
# Modes of the verifier experiment of spec 06, kept apart so the first experiment stays as it ran
VERIFIER_MODES = {"verified": 3, "verified_reflexion": 3}
# Modes of spec 11, where Python checks a statement against the database. Kept apart for the same reason
CHECKED_MODES = {"checked": 3, "checked_reflexion": 3}
MAX_LESSONS = 10

# Significance level of every statistical test
ALPHA = 0.05
