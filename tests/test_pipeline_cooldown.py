"""Durable server-directed backoff across bounded worker invocations."""

import sys
from datetime import UTC, datetime, timedelta

import chess
import chess.engine
import httpx
import pytest

from chess_coach.db import Database
from chess_coach.ingest import ingest_pgn
from chess_coach.pipeline import process_pipeline
from chess_coach.pipeline_config import PipelineConfig
from chess_coach.pipeline_status import pipeline_status


class Clock:
    def __init__(self):
        self.now = datetime.now(UTC).replace(microsecond=0)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


class Engine:
    def __init__(self):
        self.id = {"name": "Fixture Engine"}
        self.options = {}

    def configure(self, settings):
        pass

    def analyse(self, board, limit, multipv, root_moves=None):
        return [{"pv": [root_moves[0] if root_moves else next(iter(board.legal_moves))]}]

    def quit(self):
        pass


def add_game(db, number, at):
    pgn = f"""[Event "Synthetic {number}"]
[White "Learner"]
[Black "Opponent"]
[UTCDate "{at:%Y.%m.%d}"]
[UTCTime "{at:%H:%M:%S}"]
[Result "1-0"]

1. e4 e5 1-0
"""
    ingest_pgn(db, pgn)


def setup(tmp_path, monkeypatch):
    db = Database(tmp_path / "coach.sqlite")
    db.initialize()
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda _: Engine())
    config = PipelineConfig(
        learner="learner",
        engine_path=sys.executable,
        nodes=10,
        seconds_per_position=0.1,
        network_retries=0,
        network_sleep=0,
    )
    return db, config, Clock()


def test_long_server_cooldown_survives_reopen_and_allows_local_progress(tmp_path, monkeypatch):
    db, config, clock = setup(tmp_path, monkeypatch)
    add_game(db, 1, clock())
    calls = []

    def limited(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "3600"})

    first = process_pipeline(db, config, transport=httpx.MockTransport(limited), clock=clock)
    expected = (clock() + timedelta(hours=1)).isoformat()
    assert first["sync"] == {
        "status": "waiting",
        "detail": "server_backoff",
        "retry_until": expected,
        "http_status": 429,
    }
    assert first["games"][0]["stages"][0]["status"] == "complete"
    assert len(calls) == 1
    path = db.path
    db.close()
    db = Database(path)
    clock.advance(1800)
    add_game(db, 2, clock())

    def success(request):
        calls.append(request)
        return httpx.Response(200, text="")

    second = process_pipeline(db, config, transport=httpx.MockTransport(success), clock=clock)
    assert second["sync"] == {
        "status": "waiting",
        "detail": "server_backoff",
        "retry_until": expected,
    }
    assert len(calls) == 1
    assert second["games"][0]["game_id"] == 2
    health = pipeline_status(db)["health"]
    assert health["retry_until"] == expected and health["sync_status"] == "waiting"
    clock.advance(1800)
    third = process_pipeline(db, config, transport=httpx.MockTransport(success), clock=clock)
    assert third["sync"]["status"] in {"complete", "partial"}
    assert len(calls) > 1
    assert pipeline_status(db)["health"]["retry_until"] is None

    busy = httpx.MockTransport(lambda request: httpx.Response(503, headers={"Retry-After": "60"}))
    fourth = process_pipeline(db, config, transport=busy, clock=clock)
    assert fourth["sync"] == {
        "status": "waiting",
        "detail": "server_backoff",
        "retry_until": (clock() + timedelta(seconds=60)).isoformat(),
        "http_status": 503,
    }


def test_interrupted_retry_wait_keeps_deadline_for_next_process(tmp_path, monkeypatch):
    db, config, clock = setup(tmp_path, monkeypatch)
    calls = []

    def limited(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "120"})

    def interrupt(seconds):
        assert seconds == 120
        raise KeyboardInterrupt()

    transport = httpx.MockTransport(limited)
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.pipeline_network_budget.time.sleep", interrupt)
        with pytest.raises(KeyboardInterrupt):
            process_pipeline(db, replace_config(config), transport=transport, clock=clock)
    expected = (clock() + timedelta(seconds=120)).isoformat()
    path = db.path
    db.close()
    db = Database(path)
    health = pipeline_status(db)["health"]
    assert health["retry_until"] == expected
    assert health["sync_status"] == "waiting" and health["sync_detail"] == "server_backoff"
    resumed = process_pipeline(db, config, transport=transport, clock=clock)
    assert resumed["sync"]["status"] == "waiting" and len(calls) == 1


def replace_config(config):
    from dataclasses import replace

    return replace(config, network_retries=1, network_sleep=120, network_seconds=180)


def test_due_retry_runs_during_analysis_and_survives_reopen(tmp_path, monkeypatch, capsys):
    import threading

    from chess_coach.pipeline_sync import sync_result
    from chess_coach.pipeline_work import run_analysis

    project = tmp_path / "project"
    data = project / ".runtime" / "data"
    data.mkdir(parents=True)
    db, config, clock = setup(data, monkeypatch)
    add_game(db, 1, clock())
    started = threading.Event()
    release = threading.Event()
    errors = []

    class SlowEngine(Engine):
        def analyse(self, board, limit, multipv, root_moves=None):
            started.set()
            assert release.wait(20)
            return super().analyse(board, limit, multipv, root_moves=root_moves)

    def analyze():
        worker_db = Database(db.path)
        try:
            result = run_analysis(worker_db, 1, "fixture", config, "fixture")
            assert result["status"] == "complete"
        except BaseException as exc:
            errors.append(exc)
        finally:
            worker_db.close()

    limited = httpx.MockTransport(lambda request: httpx.Response(429))
    first = process_pipeline(db, config, transport=limited, clock=clock)
    assert first["sync"]["status"] == "waiting"
    _scheduled_storage_and_capture_scope(db, project, monkeypatch, capsys)
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda _: SlowEngine())
    db.close()
    db = Database(data / "coach.sqlite")
    calls = []

    def success(request):
        calls.append(request)
        return httpx.Response(200, text="")

    transport = httpx.MockTransport(success)
    assert sync_result(db, config, None, transport, clock, retry_only=True) is None
    clock.advance(60)
    worker = threading.Thread(target=analyze)
    worker.start()
    try:
        assert started.wait(20)
        result = sync_result(db, config, None, transport, clock, retry_only=True)
        assert result["status"] in {"complete", "partial"}
        assert calls and worker.is_alive()
        assert pipeline_status(db)["health"]["retry_until"] is None
        assert sync_result(db, config, None, transport, clock, retry_only=True) is None
    finally:
        release.set()
        worker.join(20)
    assert not worker.is_alive() and not errors


def _scheduled_storage_and_capture_scope(db, project, monkeypatch, capsys):
    import subprocess
    from types import SimpleNamespace

    from chess_coach import (
        native_upgrade_capacity,
        ops_retry,
        ops_worker,
        recovery_capacity,
        tactical_course_capacity,
    )
    from chess_coach.objective_work_scope import require_capture_scope
    from chess_coach.recovery_deadline import Deadline

    real_allocated = ops_worker.allocated
    pending = [{"objective_version": "capture-target-v1"}]
    with pytest.raises(ValueError, match="explicit --project-root"):
        require_capture_scope(db, pending, "learner")
    before = db.path.read_bytes()
    retry_until = pipeline_status(db)["health"]["retry_until"]
    calls = []

    with monkeypatch.context() as patch:
        patch.setenv("CHESS_PROJECT_ROOT", str(project))
        patch.setenv("LICHESS_USERNAME", "learner")
        patch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        patch.setattr(sys, "argv", ["scheduled"])
        patch.setattr(ops_worker, "database_path", lambda: db.path)
        patch.setattr(ops_worker, "_release_root", lambda: project)
        patch.setattr(ops_retry, "database_path", lambda: db.path)
        patch.setattr(
            ops_worker.shutil,
            "disk_usage",
            lambda _root: SimpleNamespace(free=ops_worker.WORKING_BYTES + ops_worker.RESERVE + 1),
        )
        patch.setattr(
            ops_worker,
            "allocated",
            lambda *_args: (
                ops_worker.PROJECT_LIMIT - ops_worker.RESERVE - ops_worker.WORKING_BYTES + 1
            ),
        )
        patch.setattr(ops_worker, "cli_main", lambda **_kwargs: calls.append("worker"))
        patch.setattr(ops_retry, "sync_result", lambda *_args, **_kwargs: None)
        open_database = ops_retry.Database

        def retry_database(*args, **kwargs):
            calls.append("retry_open")
            return open_database(*args, **kwargs)

        def capture_queue(opened, subject):
            require_capture_scope(opened, pending, subject)
            calls.append(("capture", opened.capture_root))

        patch.setattr(ops_retry, "Database", retry_database)
        patch.setattr(ops_retry, "process_objectives", capture_queue)
        ops_worker.main()
        ops_retry.main()
        assert calls == [] and sys.argv == ["scheduled"]
        assert db.path.read_bytes() == before
        assert pipeline_status(db)["health"]["retry_until"] == retry_until
        assert capsys.readouterr().out.count('"storage_capacity"') == 2

        assert recovery_capacity.PROJECT_LIMIT == 11 * 1024**3
        assert ops_worker.PROJECT_LIMIT == tactical_course_capacity.PROJECT_LIMIT
        assert ops_worker.PROJECT_LIMIT == recovery_capacity.PROJECT_LIMIT
        assert ops_worker.WORKING_BYTES == 256 * 1024**2
        assert ops_worker.RESERVE == 64 * 1024**2
        assert tactical_course_capacity.RESERVE == 8 * 1024**2
        patch.setattr(ops_worker, "allocated", lambda *_args: 10 * 1024**3 + 1024)
        ops_worker.main()
        ops_retry.main()
        assert calls == ["worker", "retry_open", ("capture", project.resolve())]
        assert pipeline_status(db)["health"]["retry_until"] == retry_until

        timeouts = []

        def nine_second_du(command, **kwargs):
            assert command[:2] == ["du", "-sk"]
            timeout = kwargs["timeout"]
            timeouts.append(timeout)
            if timeout < 9:
                raise subprocess.TimeoutExpired(command, timeout)
            return SimpleNamespace(stdout="1\tfixture\n")

        calls.clear()
        stable = db.path.read_bytes()
        capsys.readouterr()
        with patch.context() as slow:
            slow.setattr(ops_worker, "allocated", real_allocated)
            slow.setattr(recovery_capacity.subprocess, "run", nine_second_du)
            slow.setattr(sys, "argv", ["scheduled-slow"])
            admitted = native_upgrade_capacity.admission(project, db.path, 1, 1, Deadline(60))
            assert admitted["project_allocated_bytes"] == 1024
            ops_worker.main()
            ops_retry.main()
            assert timeouts[0] > 9 and all(value < 9 for value in timeouts[1:])
            assert len(timeouts) == 3
            assert calls == [] and sys.argv == ["scheduled-slow"]
            assert db.path.read_bytes() == stable
            assert pipeline_status(db)["health"]["retry_until"] == retry_until
            assert capsys.readouterr().out.count('"storage_capacity"') == 2
