"""Run one real generated upgrade and three SQLite resource failures."""

import hashlib
import os
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from tests.native_conditional_workflow import _application, _json, _receipt, _run, _sha


def _tool(root):
    import chess_coach
    from chess_coach.native_upgrade_tool import MODULES

    source = Path(chess_coach.__file__).resolve().parent
    commit = "b" * 40
    release = root / ".runtime" / "releases" / commit
    target = release / "source" / "src" / "chess_coach"
    target.mkdir(parents=True)
    (release / "COMMIT").write_text(commit + "\n")
    for name in MODULES:
        shutil.copyfile(source / f"{name}.py", target / f"{name}.py")
    return commit


def _restore(root, original):
    source, target = root / "source.sqlite", root / "restored.sqlite"
    a, b = root / "a.gz", root / "b.gz"
    source.write_bytes(original)
    argv = [
        sys.executable,
        "-I",
        "-B",
        "-m",
        "chess_coach.cli",
        "offline-gzip-pair",
        str(source),
        str(a),
        str(b),
        str(target),
        "--project-root",
        str(root),
        "--acknowledge-source-unlink",
    ]
    code, output, error = _run(argv)
    assert code == 0 and _json(output, error)["status"] == "verified", error
    assert _json(output, error)["comparison"] == "complete_bytes_against_second_archive"
    assert not source.exists() and target.read_bytes() == original
    log = root / "restore.log"
    log.write_text(output)
    return target, a, b, root / "a.gz.pair.json", log


def _arguments(root, original):
    target, a, b, metadata, log = _restore(root, original)
    app = _application(root)
    tool = _tool(root)
    consent = hashlib.sha256(b"synthetic maintenance consent").hexdigest()
    receipt = _receipt(root, target, metadata, log, consent)
    witness = root / "witness.bin"
    with witness.open("wb") as stream:
        stream.write(b"x" * 4096)
        stream.flush()
        os.fsync(stream.fileno())
    args = [
        str(target),
        "--project-root",
        str(root),
        "--pair-a",
        str(a),
        "--pair-b",
        str(b),
        "--pair-metadata",
        str(metadata),
        "--restore-receipt",
        str(receipt),
        "--receipt-sha256",
        _sha(receipt),
        "--consent-sha256",
        consent,
        "--allocation-witness",
        str(witness),
        "--application-commit",
        app,
        "--tool-commit",
        tool,
        "--witness-fsynced",
        "--acknowledge-offline-maintenance",
    ]
    return target, (a, b, metadata), args


def _rows(before, after):
    from chess_coach.recovery_fidelity_query import query_for
    from chess_coach.recovery_fidelity_rows import _equal
    from chess_coach.recovery_fidelity_tables import tables

    with (
        closing(sqlite3.connect(before.as_uri() + "?mode=ro", uri=True)) as old,
        closing(sqlite3.connect(after.as_uri() + "?mode=ro", uri=True)) as new,
    ):
        old.text_factory = bytes
        new.text_factory = bytes
        old.execute("PRAGMA temp_store=MEMORY")
        new.execute("PRAGMA temp_store=MEMORY")
        for name, without_rowid in tables(old):
            query = query_for(old, name, without_rowid)
            for left, right in zip(old.execute(query), new.execute(query), strict=True):
                assert _equal(left, right)
        assert new.execute("PRAGMA user_version").fetchone()[0] == 42
        assert new.execute("PRAGMA integrity_check(1)").fetchone()[0] == b"ok"
        assert new.execute("PRAGMA foreign_key_check").fetchone() is None
        assert new.execute("PRAGMA index_info(idx_games_source_id)").fetchone()[2] == b"source_id"


def _one(root, original, mode):
    case = root / ("bounded-" + mode)
    case.mkdir()
    baseline = case / "baseline.sqlite"
    baseline.write_bytes(original)
    if mode == "success":
        with closing(sqlite3.connect(baseline)) as fixture:
            fixture.execute("CREATE TABLE synthetic_free_pages(value BLOB)")
            fixture.execute("INSERT INTO synthetic_free_pages VALUES(zeroblob(8192))")
            fixture.execute("DROP TABLE synthetic_free_pages")
            fixture.commit()
            assert fixture.execute("PRAGMA freelist_count").fetchone()[0] > 0
        original = baseline.read_bytes()
    target, recovery, args = _arguments(case, original)
    hashes = [_sha(path) for path in recovery]
    if mode in {"nomem", "interrupt"}:
        driver = Path(__file__).with_name("native_bounded_driver.py")
        argv = [sys.executable, "-I", "-B", str(driver), mode, *args]
    else:
        argv = [sys.executable, "-I", "-B", "-m", "chess_coach.native_upgrade_operator", *args]
    if mode == "full":
        argv.extend(("--max-page-count", str(len(original) // 4096)))
    if mode == "success":
        wrong_consent = argv.copy()
        wrong_consent[wrong_consent.index("--consent-sha256") + 1] = "f" * 64
        refused_code, refused_output, refused_error = _run(wrong_consent)
        assert refused_code == 1
        assert _json(refused_output, refused_error) == {
            "status": "refused",
            "activation_allowed": False,
            "error_type": "ValueError",
        }
        assert target.read_bytes() == original
        assert [_sha(path) for path in recovery] == hashes
    code, output, error = _run(argv)
    report = _json(output, error)
    assert not report["activation_allowed"]
    assert [_sha(path) for path in recovery] == hashes
    if mode == "success":
        assert code == 0 and report["status"] == "verified", error
        assert report["physical_pair_matched_at_admission"]
        assert "physical_pair_current" not in report
        assert report["freelist_pages"] > 0
        assert report["journal_existing_pages_bound"] == min(
            report["page_count"], report["metadata_sector_pages"] + 16 * report["freelist_pages"]
        )
        _rows(baseline, target)
        return
    status = "rollback_unverified" if mode == "nomem" else "rolled_back"
    assert code == 1 and report["status"] == status, error
    assert report["failure"] == {"full": "full", "nomem": "nomem", "interrupt": "interrupted"}[mode]
    if mode == "nomem":
        assert "synthetic-real-sqlite-nomem" in error
    if mode == "interrupt":
        assert "synthetic-real-sqlite-interrupt-after-ddl" in error
    assert target.read_bytes() == original
    with closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 32
        assert connection.execute("PRAGMA integrity_check(1)").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchone() is None


def exercise(root, original):
    for mode in ("success", "full", "nomem", "interrupt"):
        _one(root, original, mode)
