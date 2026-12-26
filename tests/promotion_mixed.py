"""Include an eligible recurring fork and a genuine public mate alongside promotion."""

import chess

from chess_coach.public_training import import_collection
from chess_coach.unified_session_events import show
from tests.promotion_forms import _forms, _get, _play, _post
from tests.test_objective_promotion import CONTENT, MANIFEST, ROOT, SUBJECT


def mixed_db(path, patch, tmp_path):
    from chess_coach.public_mate_contract import OBJECTIVE
    from tests.objective_fork_support import owned_fork
    from tests.test_public_training import MATE, file_set

    db, _ = owned_fork(path, patch, "f6g5")
    _repeat_fork(db)
    assert import_collection(db, CONTENT, CONTENT, MANIFEST, project_root=ROOT)["accepted"] == 8
    source, manifest, _ = file_set(
        tmp_path, rows=[("white-m1", MATE.replace(" 1 2", " 0 2"), OBJECTIVE, ["c5f8"])]
    )
    assert import_collection(db, source, source, manifest, project_root=tmp_path)["accepted"] == 1
    return db


def mixed_offers(first):
    forms = list(_forms(_get(first, "/plan"), "start"))
    assert {"public", "own-game"} <= {f["source_type"] for f in forms}
    mate = next(f for f in forms if f.get("key") == "white-m1")
    assert mate["prerequisite_token"]


def _mate_control(db, first):
    # Public mate accepts the alternate queen move and keeps its own notice.
    mate = next(f for f in _forms(_get(first, "/plan"), "start") if f.get("key") == "white-m1")
    url = _post(first, "start", mate)
    answer = _play(first, url, "c5c8")
    assert chess.Board(show(db, answer["attempt"], SUBJECT)["fen"]).is_checkmate()
    assert "The checkmate objective was verified." in _get(first, url)
    assert "gave checkmate" in _get(first, url)


def _repeat_fork(db):
    """Daily requires the fork miss in at least two independent games."""
    import io
    import sys

    import chess.pgn

    from chess_coach.fork_detector import process_decision
    from chess_coach.ingest import ingest_pgn
    from chess_coach.pipeline_config import PipelineConfig
    from chess_coach.pipeline_inputs import engine_identity, game_input
    from chess_coach.pipeline_work import run_analysis

    source = db.connection.execute("SELECT pgn FROM games WHERE id=1").fetchone()[0]
    game = chess.pgn.read_game(io.StringIO(source))
    assert game is not None
    config = PipelineConfig(
        learner=SUBJECT, engine_path=sys.executable, nodes=100, deep_enabled=False
    )
    # The undated source game alone cannot establish recurrence.
    for index, day in enumerate(("2025.12.29", "2025.12.30"), 2):
        game.headers.update(UTCDate=day, UTCTime="12:00:00")
        ingest_pgn(db, str(game))
        result = run_analysis(
            db, index, game_input(db, index), config, engine_identity(sys.executable)
        )
        assert result["status"] == "complete"
        position = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? ORDER BY ply LIMIT 1", (index,)
        ).fetchone()[0]
        assert process_decision(db, position, SUBJECT)["evidence_ids"]
