"""Displace a scheduled fork from both bounded previews using real analyses."""

import io
import sys
from datetime import timedelta

import chess.pgn

from chess_coach.fork_detector import process_decision
from chess_coach.ingest import ingest_pgn
from chess_coach.objective_fork_contract import MISS_VERSION
from chess_coach.objective_fork_list import candidates
from chess_coach.pipeline_config import PipelineConfig
from chess_coach.pipeline_inputs import engine_identity, game_input
from chess_coach.pipeline_work import run_analysis
from chess_coach.unified_session_recent import recent
from chess_coach.unified_sessions import start
from tests.fork_defense_schedule import START, Clock, count, get, post
from tests.fork_execution_support import PLAN, _scheduled
from tests.objective_fork_support import SUBJECT


def _games(db, indices, *, source=None):
    if source is None:
        source = db.connection.execute("SELECT pgn FROM games WHERE id=1").fetchone()[0]
    config = PipelineConfig(
        learner=SUBJECT, engine_path=sys.executable, nodes=100, deep_enabled=False
    )
    for index in indices:
        game = chess.pgn.read_game(io.StringIO(source))
        assert game is not None
        game.headers["UTCDate"] = f"2026.01.{index:02}"
        game.headers["UTCTime"] = "12:00:00"
        ingest_pgn(db, str(game))
        result = run_analysis(
            db, index, game_input(db, index), config, engine_identity(sys.executable)
        )
        assert result["status"] == "complete"
        position = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? ORDER BY ply LIMIT 1", (index,)
        ).fetchone()[0]
        assert process_decision(db, position, SUBJECT)["evidence_ids"] == [index]


def _displace(db, attempt, key=4):
    # Shift source keys and session times independently so neither preview
    # can accidentally supply the link being tested.
    newest = key + 10
    Clock.at += timedelta(seconds=1)
    _games(db, range(key + 1, newest + 1))
    for n in range(21):
        start(
            db,
            attempt_id=f"practice-{n}",
            subject=SUBJECT,
            source_type="own-game",
            version=MISS_VERSION,
            key=str(newest),
        )
    assert [row["key"] for row in candidates(db, SUBJECT)["candidates"]] == [
        str(n) for n in range(newest, key, -1)
    ]
    assert attempt not in {r["attempt_id"] for r in recent(db, SUBJECT)}


def _signed(db, client):
    # Use the actual signed window and retain its single-start semantics.
    _games(db, range(2, 5))
    (form,) = _scheduled(get(client, PLAN))
    assert form["key"] == "4" and form["snapshot"]
    post(client, START, form | {"window_offer": "bad" + form["window_offer"]}, 400)
    post(client, START, {k: v for k, v in form.items() if k != "snapshot"}, 400)
    assert count(db, "unified_sessions") == 0
    url = post(client, START, form)
    post(client, START, form, 400)
    assert count(db, "unified_sessions") == 1
    return url
