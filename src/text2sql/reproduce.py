"""Spec 13: rebuilds every derived file from the committed logs and sheets and checks that nothing changes. Calls no API."""

import argparse
import os
import subprocess
import sys
import warnings

from text2sql.config import DEMO_DIR, FIGURE_DIR, RAW_DIR, ROOT

DATA_DIR = ROOT / "data"
# Every command that rebuilds files without the API, in the order of the specs: what it rebuilds, then its arguments
STEPS = [
    ("spec 01: Spider download and the English benchmark files", ["-m", "text2sql.selection"]),
    ("spec 02: Roman Urdu benchmark files from the review sheets", ["-m", "text2sql.translation"]),
    ("spec 05: scores of the pilot", ["-m", "text2sql.evaluation", "pilot"]),
    ("spec 05: scores of the 1,200 test runs", ["-m", "text2sql.evaluation", "test"]),
    ("spec 06: scores of the verifier pilot", ["-m", "text2sql.evaluation", "pilot", "--name", "pilot_verified"]),
    ("spec 06: scores of the 800 verifier test runs", ["-m", "text2sql.evaluation", "test", "--name", "test_verified"]),
    ("spec 07: scores of the pilot with the Opus verifier", ["-m", "text2sql.evaluation", "pilot", "--name", "pilot_verified_opus"]),
    ("spec 07: table of the replay check", ["-m", "text2sql.replay", "claude-opus-5-5", "--name", "replay_opus"]),
    ("spec 08: causes of the 40 labelled failures", ["-m", "text2sql.analysis"]),
    ("spec 09: benchmark files of the spelling variants", ["-m", "text2sql.variants"]),
    ("spec 09: scores of the spelling variants", ["-m", "text2sql.evaluation", "variants"]),
    ("spec 10: shop database, question files and scores", ["-m", "text2sql.shop"]),
    ("spec 11: scores of the checked pilot", ["-m", "text2sql.evaluation", "pilot", "--name", "pilot_checked"]),
    ("spec 11: count of the gold review sheets", ["-m", "text2sql.analysis", "--gold"]),
    ("spec 12: both metrics of the pilot", ["-m", "text2sql.semantic", "pilot"]),
    ("spec 12: both metrics of the test set", ["-m", "text2sql.semantic", "test"]),
]
# Downloads and built databases: ignored by git and made again by the steps
REBUILT_FOLDERS = (RAW_DIR.parent, DEMO_DIR / "database")
# A key that opens nothing, so no step and no notebook can spend money, whatever it does
NO_KEY = "no-key-during-reproduce"
SAFE = {"ANTHROPIC_API_KEY": NO_KEY, "PYTHONUTF8": "1"}


def snapshot(folders, skipped=REBUILT_FOLDERS):
    """The bytes and the change time of every file under the folders, without the downloads and the built databases."""
    files = [path for folder in folders for path in sorted(folder.rglob("*")) if path.is_file() and not any(skip in path.parents for skip in skipped)]
    return {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in files}


def run_notebooks(folder=ROOT / "notebooks"):
    """Execute every notebook in memory and return the names of those that fail. The stored notebooks are not rewritten."""
    import nbformat
    from nbclient import NotebookClient

    # The kernels take over the settings of this process, the key that opens nothing included
    os.environ |= SAFE
    # Windows prints a notice about its event loop for every kernel, which is no problem here
    warnings.filterwarnings("ignore", message="Proactor event loop")
    failed = []
    for path in sorted(folder.glob("*.ipynb")):
        try:
            # The kernel python3 is the Python that runs this check, so no kernel has to be registered first. Its start notices are not shown
            NotebookClient(nbformat.read(path, as_version=4), timeout=1800, kernel_name="python3", resources={"metadata": {"path": str(folder)}}).execute(stderr=subprocess.DEVNULL)
        except Exception as error:
            # A failing cell carries the name and the text of its error
            failed.append(f"{path.name}: {getattr(error, 'ename', type(error).__name__)}: {str(getattr(error, 'evalue', error))[-300:]}")
        print(f"{'FAILED' if failed and failed[-1].startswith(path.name) else 'ok    '} notebook {path.name}", flush=True)
    return failed


def rebuild(steps=STEPS, folders=(DATA_DIR, FIGURE_DIR), strict=DATA_DIR, notebooks=False, root=ROOT):
    """Run every step, then compare each file with what it was before. A file that changed is reported and put back."""
    before = snapshot(folders)
    failed = []
    for label, arguments in steps:
        done = subprocess.run([sys.executable, *arguments], cwd=root, env={**os.environ, **SAFE}, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(f"{'ok    ' if done.returncode == 0 else 'FAILED'} {label}", flush=True)
        if done.returncode:
            failed.append(f"{label}: {(done.stderr or done.stdout).strip()[-300:]}")
    failed += run_notebooks() if notebooks else []
    after = snapshot(folders)
    changed = [path for path in before if path in after and after[path][0] != before[path][0]]
    # A data file must come back byte for byte. A figure may differ by machine, since fonts and drawing libraries do
    report = {
        "failed": failed,
        "identical": [path for path in before if path in after and after[path][1] != before[path][1] and path not in changed],
        "untouched": sum(path in after and after[path][1] == before[path][1] for path in before),
        "different": [path for path in changed if strict in path.parents],
        "redrawn": [path for path in changed if strict not in path.parents],
        "new": [path for path in after if path not in before],
        "missing": [path for path in before if path not in after],
    }
    # The check leaves the folder as it found it
    for path in [*changed, *report["missing"]]:
        path.write_bytes(before[path][0])
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Rebuild every derived file from the committed logs and check that nothing changes. Calls no API.")
    parser.add_argument("--notebooks", action="store_true", help="also execute the notebooks, which takes several minutes")
    options = parser.parse_args(argv)
    report = rebuild(notebooks=options.notebooks)
    print(f"\nFiles checked: {report['untouched'] + len(report['identical']) + len(report['different']) + len(report['redrawn'])} | rebuilt and identical: {len(report['identical'])} | not rebuilt: {report['untouched']} | figures drawn differently on this machine: {len(report['redrawn'])}")
    for name in ("failed", "different", "new", "missing"):
        for entry in report[name]:
            print(f"{name.upper()}: {entry}")
    good = not any(report[name] for name in ("failed", "different", "new", "missing"))
    print("REPRODUCED: every rebuilt file equals the committed one, byte for byte." if good else "NOT REPRODUCED: see the lines above. Changed files were put back.")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
