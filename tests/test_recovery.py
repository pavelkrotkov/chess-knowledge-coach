"""SQLite online recovery preserves data and never migrates the source."""

import json
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from chess_coach.db import Database
from chess_coach.evidence_review import review_evidence
from chess_coach.fact_runs import record_fact_run
from chess_coach.mapping_runs import record_mapping_run_in_transaction
from chess_coach.mapping_transaction import mapping_transaction
from chess_coach.puzzle_sessions import start_attempt
from chess_coach.recovery import backup_database, restore_database
from chess_coach.training import create_training_item, review_item
from chess_coach.training_feedback import puzzle_training_ref, submit_training_move


def populated_wal(path: Path) -> Database:
    db = Database(path)
    db.initialize()
    assert db.connection.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    db.connection.execute("PRAGMA wal_autocheckpoint=0")
    db.connection.execute(
        "INSERT INTO games(pgn,white,black,result) VALUES ('fixture','A','B','1-0')"
    )
    db.connection.execute(
        "INSERT INTO positions(game_id,ply,fen,san,uci) VALUES (1,1,'fen','e4','e2e4')"
    )
    db.connection.commit()
    facts = record_fact_run(
        db,
        position_id=1,
        producer="fixture",
        detector_version="v1",
        input_data={},
        facts=[{"fact_type": "fork", "payload": {}}],
    )
    with mapping_transaction(db):
        mapped = record_mapping_run_in_transaction(
            db,
            position_id=1,
            producer="fixture",
            mapper_version="v1",
            subject="learner",
            operation="execute",
            scope_key="test",
            input_data={},
            mappings=[
                {
                    "skill": "fork",
                    "outcome": "success",
                    "confidence": 1,
                    "fact_ids": facts["fact_ids"],
                    "context": {},
                    "observation_at": None,
                }
            ],
        )
    review_evidence(db, mapped["evidence_ids"][0], decision="accept", actor="fixture-reviewer")
    item = create_training_item(
        db, source_type="canonical", source_ref="fixture", skill="fork", operation="execute"
    )
    review_item(db, item, "good", elapsed_seconds=3)
    db.connection.execute(
        "INSERT INTO puzzle_corpora(version,source,checksum) VALUES('v1','fixture','checksum')"
    )
    db.connection.execute("""INSERT INTO puzzles
        (puzzle_id,corpus_id,fen,source,solution,rating,rating_deviation,themes_json,objective)
        VALUES ('p1',1,'6k1/8/6K1/2Q5/8/8/8/8 b - - 0 1','','g8h8 c5f8',1200,80,'[]','execute')""")
    db.connection.commit()
    start_attempt(db, attempt_id="fixture-attempt", version="v1", puzzle_id="p1")
    puzzle_item = create_training_item(
        db,
        source_type="puzzle",
        source_ref=puzzle_training_ref("v1", "p1"),
        skill="mate_in_one",
        operation="execute",
    )
    submit_training_move(
        db,
        "fixture-attempt",
        event_id="terminal",
        move="c5c8",
        item_id=puzzle_item,
        subject="learner",
    )
    return db


def test_wal_online_backup_and_restore_preserve_all_history(tmp_path, monkeypatch):
    source = tmp_path / "live.sqlite"
    db = populated_wal(source)
    from chess_coach.analysis_provenance import attach, values

    db.connection.execute("UPDATE analysis_provenance_settings SET compact=1 WHERE id=1")
    stored = values(db.connection, '{"nodes": 100}', '{"net": "fixture"}', '{"machine": "test"}')
    run = db.connection.execute(
        "INSERT INTO analysis_runs(game_id,engine,engine_version,config_json,nnue,compatibility_json) VALUES(1,'fixture','v1',?,?,?)",
        stored[:3],
    ).lastrowid
    attach(db.connection, run, stored[3])
    db.connection.commit()
    expected_run = tuple(
        db.connection.execute("SELECT * FROM analysis_runs_read WHERE id=?", (run,)).fetchone()
    )
    older_primary = db.connection.execute(
        "INSERT INTO analysis_runs(game_id,engine,engine_version,config_json,nnue,compatibility_json) VALUES(1,'fixture','older',?,?,?)",
        stored[:3],
    ).lastrowid
    assert isinstance(older_primary, int)
    attach(db.connection, older_primary, stored[3])
    db.connection.execute(
        "INSERT INTO engine_outputs(run_id,position_id) VALUES(?,1)", (older_primary,)
    )
    primary_run = db.connection.execute(
        "INSERT INTO analysis_runs(game_id,engine,engine_version,config_json,nnue,compatibility_json) VALUES(1,'fixture','v2',?,?,?)",
        stored[:3],
    ).lastrowid
    assert isinstance(primary_run, int)
    attach(db.connection, primary_run, stored[3])
    db.connection.execute(
        "INSERT INTO engine_outputs(run_id,position_id) VALUES(?,1)", (primary_run,)
    )
    db.connection.commit()
    db.connection.execute("UPDATE detector_input_settings SET compact=1 WHERE id=1")
    db.connection.execute("UPDATE digest_settings SET compact=1 WHERE id=1")
    db.connection.commit()
    compact = record_fact_run(
        db,
        position_id=1,
        producer="compact-fixture",
        detector_version="v1",
        input_data={"source": "fixture"},
        facts=[{"fact_type": "pin", "payload": {}}],
    )
    expected_detector = tuple(
        db.connection.execute(
            "SELECT * FROM detector_runs_read WHERE id=?", (compact["run_id"],)
        ).fetchone()
    )
    assert (
        db.connection.execute(
            "SELECT input_json FROM detector_runs WHERE id=?", (compact["run_id"],)
        ).fetchone()[0]
        == ""
    )
    with mapping_transaction(db):
        mapped = record_mapping_run_in_transaction(
            db,
            position_id=1,
            producer="compact-fixture",
            mapper_version="v1",
            subject="learner",
            operation="execute",
            scope_key="compact",
            input_data={},
            mappings=[],
        )
    expected_mapping = tuple(
        db.connection.execute(
            "SELECT * FROM mapping_runs_read WHERE id=?", (mapped["run_id"],)
        ).fetchone()
    )
    assert Path(str(source) + "-wal").stat().st_size > 0
    # File-only checks do not create the missing SQLite shared index.
    from shutil import copyfile

    unindexed = tmp_path / "unindexed.sqlite"
    copyfile(source, unindexed)
    copyfile(Path(str(source) + "-wal"), Path(str(unindexed) + "-wal"))
    unindexed_copy = tmp_path / "unindexed-copy.sqlite"
    assert (
        backup_database(unindexed, unindexed_copy, project_root=tmp_path, check_only=True)["status"]
        == "fits"
    )
    assert not Path(str(unindexed) + "-shm").exists() and not unindexed_copy.exists()
    assert backup_database(unindexed, unindexed_copy, project_root=tmp_path) == unindexed_copy
    closed = tmp_path / "closed-wal.sqlite"
    with sqlite3.connect(closed) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("CREATE TABLE fixture(id INTEGER)")
    connection.close()
    assert not Path(str(closed) + "-wal").exists()
    closed_copy = tmp_path / "closed-copy.sqlite"
    from chess_coach import recovery_physical

    estimate = backup_database(closed, closed_copy, project_root=tmp_path, check_only=True)
    assert estimate["status"] == "fits" and estimate["source_sidecar_allowance_bytes"] > 0
    assert not Path(str(closed) + "-shm").exists() and not closed_copy.exists()
    with monkeypatch.context() as patch:
        patch.setattr(recovery_physical, "allocated", lambda *_: 0)
        patch.setattr(
            recovery_physical,
            "PROJECT_LIMIT",
            estimate["estimated_snapshot_bytes"]
            + estimate["working_bytes"]
            + estimate["reserve_bytes"],
        )
        with pytest.raises(ValueError, match="capacity unavailable"):
            backup_database(closed, closed_copy, project_root=tmp_path)
    assert not Path(str(closed) + "-shm").exists() and not closed_copy.exists()
    original_state = recovery_physical._file_state
    calls = []

    def moving(path):
        value = original_state(path)
        if path == closed and value is not None:
            calls.append(True)
            if len(calls) > 1:
                return (*value[:3], value[3] + 1, value[4])
        return value

    with monkeypatch.context() as patch:
        patch.setattr(recovery_physical, "_file_state", moving)
        report = backup_database(closed, closed_copy, project_root=tmp_path, check_only=True)
        assert report["source_changed"] and report["status"] == "unavailable"
        calls.clear()
        patch.setattr(recovery_physical, "PROJECT_LIMIT", 1)
        report = backup_database(closed, closed_copy, project_root=tmp_path, check_only=True)
        assert report["source_changed"] and report["status"] == "insufficient"
    assert backup_database(closed, closed_copy, project_root=tmp_path).is_file()
    tables = (
        "games",
        "positions",
        "analysis_runs",
        "engine_outputs",
        "analysis_provenance",
        "analysis_run_provenance",
        "analysis_provenance_settings",
        "detector_runs",
        "detector_inputs",
        "detector_input_settings",
        "digest_settings",
        "detector_facts",
        "mapping_runs",
        "evidence_mappings",
        "evidence_review_events",
        "training_items",
        "training_attempts",
        "puzzle_sessions",
        "puzzle_session_events",
        "training_completions",
    )
    before = {
        name: [tuple(row) for row in db.connection.execute(f"SELECT * FROM {name}")]
        for name in tables
    }
    source_version = db.connection.execute("PRAGMA user_version").fetchone()[0]
    backup = tmp_path / "backup.sqlite"
    restored = tmp_path / "restored.sqlite"
    from chess_coach import recovery_capacity, recovery_capacity_guard

    with monkeypatch.context() as patch:
        patch.setattr(recovery_capacity, "PROJECT_LIMIT", 1)
        patch.setattr(recovery_physical, "PROJECT_LIMIT", 1)
        report = backup_database(source, backup, project_root=tmp_path, check_only=True)
        assert report["status"] == "insufficient" and report["estimated_snapshot_bytes"] > 0
        with pytest.raises(ValueError, match="capacity unavailable"):
            backup_database(source, backup, project_root=tmp_path)
    assert not backup.exists() and not list(tmp_path.glob(".chess-recovery-*"))
    original_snapshot = recovery_capacity.snapshot
    with monkeypatch.context() as patch:
        patch.setattr(
            recovery_capacity,
            "snapshot",
            lambda reader: (original_snapshot(reader)[0] - 1, original_snapshot(reader)[1]),
        )
        with pytest.raises(ValueError, match="pinned database size changed"):
            backup_database(source, backup, project_root=tmp_path)
    assert not backup.exists() and not list(tmp_path.glob(".chess-recovery-*"))
    with monkeypatch.context() as patch:
        patch.setattr(
            recovery_capacity_guard, "allocated", lambda *_: recovery_capacity_guard.PROJECT_LIMIT
        )
        with pytest.raises(ValueError, match="storage reserve unavailable"):
            backup_database(source, backup, project_root=tmp_path)
    assert not backup.exists() and not list(tmp_path.glob(".chess-recovery-*"))
    assert backup_database(source, backup, project_root=tmp_path) == backup
    backup_bytes = backup.read_bytes()
    assert restore_database(backup, restored, project_root=tmp_path) == restored
    assert backup.read_bytes() == backup_bytes
    assert not Path(str(backup) + "-wal").exists()
    assert not Path(str(backup) + "-shm").exists()
    for path in (backup, restored):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        with sqlite3.connect(path) as copy:
            assert copy.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert copy.execute("PRAGMA foreign_key_check").fetchall() == []
            assert copy.execute("PRAGMA user_version").fetchone()[0] == source_version
            assert (
                copy.execute("SELECT * FROM analysis_runs_read WHERE id=?", (run,)).fetchone()
                == expected_run
            )
            assert (
                copy.execute(
                    "SELECT * FROM detector_runs_read WHERE id=?", (compact["run_id"],)
                ).fetchone()
                == expected_detector
            )
            assert (
                copy.execute(
                    "SELECT * FROM mapping_runs_read WHERE id=?", (mapped["run_id"],)
                ).fetchone()
                == expected_mapping
            )
            assert {
                name: copy.execute(f"SELECT * FROM {name}").fetchall() for name in tables
            } == before
    assert db.connection.execute("PRAGMA user_version").fetchone()[0] == source_version
    assert [tuple(row) for row in db.connection.execute("SELECT * FROM games")] == before["games"]
    from types import SimpleNamespace

    from chess_coach.analysis_history_layout import _run_index
    from chess_coach.decision_runs import cheap_run
    from chess_coach.recovery import _copy
    from chess_coach.recovery_capacity import page_ceiling
    from chess_coach.recovery_gzip_memory import configure

    scoped_backup = tmp_path / "scoped-backup.sqlite"
    scoped_restore = tmp_path / "scoped-restore.sqlite"
    scoped_limit = 12 * 1024**3
    pages = db.connection.execute("PRAGMA page_count").fetchone()[0]
    with monkeypatch.context() as patch:
        patch.setattr(recovery_capacity, "PROJECT_LIMIT", 1)
        patch.setattr(recovery_physical, "PROJECT_LIMIT", 1)
        patch.setattr(recovery_capacity_guard, "PROJECT_LIMIT", 1)
        report = _copy(
            source,
            scoped_backup,
            tmp_path,
            check_only=True,
            project_limit=scoped_limit,
            max_page_count=pages,
        )
        assert report["project_limit_bytes"] == scoped_limit and report["status"] == "fits"
        assert (
            _copy(
                source,
                scoped_backup,
                tmp_path,
                project_limit=scoped_limit,
                max_page_count=pages,
            )
            == scoped_backup
        )
        assert (
            _copy(
                scoped_backup,
                scoped_restore,
                tmp_path,
                standalone=True,
                project_limit=scoped_limit,
                max_page_count=pages,
            )
            == scoped_restore
        )
        too_small = tmp_path / "too-small.sqlite"
        with pytest.raises(sqlite3.Error) as failure:
            _copy(
                source,
                too_small,
                tmp_path,
                project_limit=scoped_limit,
                max_page_count=1,
            )
        assert failure.value.sqlite_errorcode & 255 == sqlite3.SQLITE_FULL
        assert not too_small.exists() and not list(tmp_path.glob(".chess-recovery-*"))
    assert scoped_backup.stat().st_ino != scoped_restore.stat().st_ino
    assert scoped_backup.stat().st_ino != source.stat().st_ino
    source_bytes = source.read_bytes()
    wal_bytes = Path(str(source) + "-wal").read_bytes()
    scoped_bytes = scoped_backup.read_bytes()
    with sqlite3.connect(scoped_backup) as copy, sqlite3.connect(scoped_restore) as restored_copy:
        for connection in (copy, restored_copy):
            assert connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert connection.execute("PRAGMA user_version").fetchone()[0] == source_version
            assert {
                name: connection.execute(f"SELECT * FROM {name}").fetchall() for name in tables
            } == before
        names = [
            row[0]
            for row in copy.execute(
                "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        for name in names:
            query = 'SELECT * FROM "' + name.replace('"', '""') + '"'
            rows = copy.execute(query).fetchall()
            assert rows == restored_copy.execute(query).fetchall()
            assert rows == [tuple(row) for row in db.connection.execute(query)]
        target = SimpleNamespace(connection=restored_copy)
        primary = tuple(cheap_run(target, 1, 1, None))
        explicit = tuple(cheap_run(target, 1, 1, run))
        fallback = tuple(cheap_run(target, 1, 999, None))
        assert primary[0] == primary_run > older_primary
        assert cheap_run(target, 1, 1, older_primary)[0] == older_primary
        assert explicit == expected_run and fallback == expected_run
        restored_copy.execute("PRAGMA foreign_keys=ON")
        restored_copy.execute("PRAGMA cache_spill=OFF")
        configure(restored_copy)
        ceiling = restored_copy.execute("PRAGMA page_count").fetchone()[0] + 16

        ddl = "CREATE INDEX idx_analysis_runs_game_id ON analysis_runs(game_id)"

        def create_index(*, reject=False):
            restored_copy.execute("BEGIN IMMEDIATE")
            try:
                page_ceiling(restored_copy, ceiling, apply=True)
                restored_copy.execute(ddl)
                keys = restored_copy.execute(
                    "SELECT name,desc,coll FROM pragma_index_xinfo(?) WHERE key=1",
                    ("idx_analysis_runs_game_id",),
                ).fetchall()
                assert keys == [("game_id", 0, "BINARY")]
                indexes = restored_copy.execute("PRAGMA index_list(analysis_runs)").fetchall()
                assert len(indexes) == 1
                assert tuple(indexes[0][1:]) == ("idx_analysis_runs_game_id", 0, "c", 0)
                if reject:
                    raise ValueError("fixture rollback")
                page_ceiling(restored_copy, ceiling, apply=False)
                restored_copy.commit()
            except BaseException:
                restored_copy.rollback()
                raise

        with pytest.raises(ValueError, match="fixture rollback"):
            create_index(reject=True)
        assert not restored_copy.in_transaction
        assert restored_copy.execute("PRAGMA index_list(analysis_runs)").fetchall() == []
        create_index()
        assert _run_index(restored_copy) is None
        assert restored_copy.execute("PRAGMA user_version").fetchone()[0] == source_version == 42
        assert restored_copy.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert restored_copy.execute("PRAGMA foreign_key_check").fetchall() == []
        assert [
            tuple(cheap_run(target, 1, position, selected))
            for position, selected in ((1, None), (1, run), (999, None))
        ] == [primary, explicit, fallback]
        assert (
            restored_copy.execute(
                "SELECT sql FROM sqlite_schema WHERE type='index' AND name=?",
                ("idx_analysis_runs_game_id",),
            ).fetchone()[0]
            == "CREATE INDEX idx_analysis_runs_game_id ON analysis_runs(game_id)"
        )
    assert source.read_bytes() == source_bytes
    assert Path(str(source) + "-wal").read_bytes() == wal_bytes
    assert scoped_backup.read_bytes() == scoped_bytes
    db.close()


def test_cli_backup_and_restore_do_not_initialize_or_upgrade_source(tmp_path):
    source = tmp_path / "legacy.sqlite"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE old_data(value TEXT)")
        db.execute("INSERT INTO old_data VALUES ('fixture')")
        db.execute("PRAGMA user_version=1")
    backup = tmp_path / "backup.sqlite"
    restored = tmp_path / "restored.sqlite"
    sentinel = tmp_path / "must-not-be-created.sqlite"

    def run(command, source_path, target_path, *, check_only=False):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "chess_coach.cli",
                "--db",
                str(sentinel),
                command,
                str(source_path),
                str(target_path),
                "--project-root",
                str(tmp_path),
                *(["--check-only"] if check_only else []),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        output = json.loads(result.stdout)
        if check_only:
            assert output["status"] == "fits" and output["estimated_snapshot_bytes"] > 0
            assert "not a quota" in output["scope"]
            assert not target_path.exists()
        else:
            assert output == {"status": "verified"}
        assert "fixture" not in result.stdout + result.stderr

    run("backup-db", source, backup, check_only=True)
    run("backup-db", source, backup)
    run("restore-db", backup, restored, check_only=True)
    run("restore-db", backup, restored)
    gzip_archive = tmp_path / "backup.sqlite.gz"
    gzip_restore = tmp_path / "gzip-restored.sqlite"
    gzip_command = [
        sys.executable,
        "-m",
        "chess_coach.cli",
        "--db",
        str(sentinel),
        "backup-gzip-verify",
        str(source),
        str(gzip_archive),
        str(gzip_restore),
        "--project-root",
        str(tmp_path),
    ]
    check = subprocess.run(
        [*gzip_command, "--check-only"], capture_output=True, text=True, check=True
    )
    assert json.loads(check.stdout)["status"] == "conditional"
    assert not gzip_archive.exists() and not gzip_restore.exists()
    done = subprocess.run(gzip_command, capture_output=True, text=True, check=True)
    assert json.loads(done.stdout) == {"status": "verified"}
    later_restore = tmp_path / "later-restored.sqlite"
    restore_command = [
        sys.executable,
        "-m",
        "chess_coach.cli",
        "--db",
        str(sentinel),
        "restore-gzip",
        str(gzip_archive),
        str(later_restore),
        "--project-root",
        str(tmp_path),
    ]
    check_later = subprocess.run(
        [*restore_command, "--check-only"], capture_output=True, text=True, check=True
    )
    assert json.loads(check_later.stdout)["status"] == "fits" and not later_restore.exists()
    done_later = subprocess.run(restore_command, capture_output=True, text=True, check=True)
    assert json.loads(done_later.stdout) == {"status": "verified"}
    zstd_archive = tmp_path / "backup.sqlite.zst"
    zstd_restored = tmp_path / "zstd-restored.sqlite"
    zstd_command = [
        sys.executable,
        "-m",
        "chess_coach.cli",
        "--db",
        str(sentinel),
        "backup-zstd-verify",
        str(source),
        str(zstd_archive),
        str(zstd_restored),
        "--project-root",
        str(tmp_path),
    ]
    zstd_check = subprocess.run(
        [*zstd_command, "--check-only"], capture_output=True, text=True, check=True
    )
    assert json.loads(zstd_check.stdout)["status"] == "conditional" and not zstd_archive.exists()
    zstd_done = subprocess.run(zstd_command, capture_output=True, text=True, check=True)
    assert json.loads(zstd_done.stdout) == {"status": "verified"}
    zstd_later = tmp_path / "zstd-later.sqlite"
    zstd_restore = [
        sys.executable,
        "-m",
        "chess_coach.cli",
        "--db",
        str(sentinel),
        "restore-zstd",
        str(zstd_archive),
        str(zstd_later),
        "--project-root",
        str(tmp_path),
    ]
    later_check = subprocess.run(
        [*zstd_restore, "--check-only"], capture_output=True, text=True, check=True
    )
    assert json.loads(later_check.stdout)["status"] == "fits" and not zstd_later.exists()
    later_done = subprocess.run(zstd_restore, capture_output=True, text=True, check=True)
    assert json.loads(later_done.stdout) == {"status": "verified"}
    assert (
        "fixture" not in zstd_check.stdout + zstd_check.stderr + zstd_done.stdout + zstd_done.stderr
    )
    assert "fixture" not in check.stdout + check.stderr + done.stdout + done.stderr
    assert not sentinel.exists()
    for path in (source, backup, restored, zstd_restored, zstd_later):
        with sqlite3.connect(path) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 1
            assert db.execute("SELECT value FROM old_data").fetchone()[0] == "fixture"


@pytest.mark.parametrize("operation", [backup_database, restore_database])
def test_existing_destination_is_not_modified(tmp_path, operation):
    source = tmp_path / "source.sqlite"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE sample(id INTEGER)")
    target = tmp_path / "existing.sqlite"
    target.write_bytes(b"existing-data")
    with pytest.raises(FileExistsError, match="already exists"):
        operation(source, target, project_root=tmp_path)
    assert target.read_bytes() == b"existing-data"
