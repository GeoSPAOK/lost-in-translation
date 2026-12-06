"""Spec 13: the reproduce check. Small commands stand in for the real steps, so nothing of the project is rebuilt here."""

from text2sql.reproduce import NO_KEY, STEPS, rebuild, snapshot

WRITE = "from pathlib import Path; Path(r'{path}').write_bytes({content!r})"


def test_a_rebuild_that_changes_nothing_is_reproduced(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "scores.csv").write_bytes(b"qid,correct\nT001,True\n")
    (data / "sheet.csv").write_bytes(b"qid,reviewed\nT001,yes\n")
    report = rebuild(steps=[("rewrite the scores", ["-c", WRITE.format(path=data / "scores.csv", content=b"qid,correct\nT001,True\n")])], folders=(data,), strict=data, root=tmp_path)
    # The rewritten file has the same bytes, and the sheet was not touched
    assert (report["identical"], report["untouched"]) == ([data / "scores.csv"], 1)
    assert not any(report[name] for name in ("failed", "different", "redrawn", "new", "missing"))


def test_a_changed_file_is_reported_and_put_back(tmp_path):
    data, figures = tmp_path / "data", tmp_path / "figures"
    for folder in (data, figures):
        folder.mkdir()
    (data / "scores.csv").write_bytes(b"old\n")
    (data / "gone.csv").write_bytes(b"kept\n")
    (figures / "plot.png").write_bytes(b"drawn here")
    steps = [
        ("change a data file", ["-c", WRITE.format(path=data / "scores.csv", content=b"new\n")]),
        ("draw a figure again", ["-c", WRITE.format(path=figures / "plot.png", content=b"drawn there")]),
        ("write a file that was not there", ["-c", WRITE.format(path=data / "extra.csv", content=b"x\n")]),
        ("delete a file", ["-c", f"from pathlib import Path; Path(r'{data / 'gone.csv'}').unlink()"]),
        ("fail", ["-c", "raise SystemExit('no such log')"]),
    ]
    report = rebuild(steps=steps, folders=(data, figures), strict=data, root=tmp_path)
    assert report["different"] == [data / "scores.csv"] and report["redrawn"] == [figures / "plot.png"]
    assert report["new"] == [data / "extra.csv"] and report["missing"] == [data / "gone.csv"]
    assert len(report["failed"]) == 1 and report["failed"][0].startswith("fail: ") and "no such log" in report["failed"][0]
    # The check leaves every file it knew as it found it
    assert ((data / "scores.csv").read_bytes(), (data / "gone.csv").read_bytes(), (figures / "plot.png").read_bytes()) == (b"old\n", b"kept\n", b"drawn here")


def test_no_step_can_use_a_real_key(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-real-key")
    seen = tmp_path / "key.txt"
    rebuild(steps=[("show the key", ["-c", f"import os; from pathlib import Path; Path(r'{seen}').write_text(os.environ['ANTHROPIC_API_KEY'])"])], folders=(tmp_path,), strict=tmp_path, root=tmp_path)
    assert seen.read_text() == NO_KEY
    # No step asks for a paid run: none passes --run, --verifier, --checks or --api-budget, and the agent module is never started
    arguments = [argument for _, step in STEPS for argument in step]
    assert not {"--run", "--verifier", "--checks", "--api-budget", "text2sql.agent"} & set(arguments)


def test_a_snapshot_leaves_out_downloads_and_built_databases(tmp_path):
    for name in ("results/a.csv", "raw/spider/dev.json", "demo/database/shop/shop.sqlite"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"x")
    assert list(snapshot((tmp_path,), skipped=(tmp_path / "raw", tmp_path / "demo" / "database"))) == [tmp_path / "results" / "a.csv"]
