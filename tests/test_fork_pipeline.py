"""Fork processing preserves review and narrowly qualified eligibility."""

import sys

import chess
import chess.engine
import chess.pgn
import httpx

from chess_coach.db import Database
from chess_coach.fork_detector import process_decision
from chess_coach.ingest import ingest_pgn
from chess_coach.pipeline import process_pipeline
from chess_coach.pipeline_config import PipelineConfig
from chess_coach.pipeline_inputs import engine_identity, game_input
from chess_coach.pipeline_work import run_analysis
from chess_coach.web import create_app

LEARNER = "fixture_learner"


# This engine supplies legal continuations for the synthetic starting board.
# The import workflows subclass it for the mirrored knight fork position.
class Engine:
    def __init__(self):
        self.id = {"name": "synthetic"}
        self.options = {}

    def configure(self, settings):
        pass

    def analyse(self, board, limit, multipv, root_moves=None):
        if not board.move_stack:
            missed = root_moves and root_moves[0].uci() == "h1g1"
            moves = ["h1g1", "e8f8", "b5c7", "h7h6"] if missed else ["b5c7", "e8f8", "c7a8", "h7h6"]
            score = 0 if missed else 600
            pv = [chess.Move.from_uci(move) for move in moves]
        else:
            pv = [root_moves[0] if root_moves else next(iter(board.legal_moves))]
            score = 0
        return [
            {
                "score": chess.engine.PovScore(chess.engine.Cp(score), board.turn),
                "pv": pv,
                "nodes": 100,
                "depth": 5,
            }
        ]

    def quit(self):
        pass


def make_game(path, monkeypatch, played="h1g1"):
    board = chess.Board("r3k3/7p/8/1N6/8/8/6P1/7K w - - 0 1")
    game = chess.pgn.Game()
    game.setup(board)
    game.headers["White"] = LEARNER
    game.headers["Black"] = "fixture_opponent"
    game.headers["Result"] = "*"
    game.headers["UTCDate"] = "2026.01.01"
    game.headers["UTCTime"] = "12:00:00"
    node = game.add_variation(board.parse_uci(played))
    board.push_uci(played)
    node.add_variation(board.parse_uci("e8f8"))
    db = Database(path)
    db.initialize()
    ingest_pgn(db, str(game))
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda _: Engine())
    config = PipelineConfig(
        learner=LEARNER, engine_path=sys.executable, nodes=100, deep_enabled=False
    )
    # Keep the analysis stage real. Only the external engine is replaced,
    # so the pipeline records its usual inputs, positions and provenance.
    result = run_analysis(db, 1, game_input(db, 1), config, engine_identity(sys.executable))
    assert result["status"] == "complete"
    return db, config


def test_fork_source_replay_review_and_eligibility(tmp_path, monkeypatch):
    db, _ = make_game(tmp_path / "fork.sqlite", monkeypatch)
    first = process_decision(db, 1, LEARNER)
    assert first["outcome"] == "failure"
    evidence_id = first["evidence_ids"][0]
    from tests.fork_pipeline_review import replay, supersede

    replay(db, evidence_id, monkeypatch)
    supersede(db, evidence_id, monkeypatch)
    db.close()


def test_automatic_worker_and_private_browser_show_source_fork(tmp_path, monkeypatch):
    path = tmp_path / "worker.sqlite"
    db, config = make_game(path, monkeypatch)
    report = process_pipeline(
        db, config, transport=httpx.MockTransport(lambda request: httpx.Response(200))
    )
    assert report["forks"]["outcomes"]["failure"] == 1
    row = db.connection.execute(
        "SELECT id FROM evidence_mappings WHERE skill=?", ("fork",)
    ).fetchone()
    app = create_app(
        db_path=path,
        subject=LEARNER,
        actor="fixture_reviewer",
        corpus="test",
        login="fixture-login",
        origin="https://coach.invalid",
    )
    page = app.test_client().get(
        f"/evidence/{row['id']}",
        base_url="https://coach.invalid",
        headers={"Tailscale-User-Login": "fixture-login"},
    )
    assert page.status_code == 200
    assert b"Fork source: current" in page.data and b"Nc7+" in page.data
    assert b"Provisional bounded observation" in page.data and b"Source position" in page.data
    db.close()

    # Exercise the same detector through repeated imports, including the
    # private browser and the bounded course builder, in isolated databases.
    from tests.fork_import_workflow import exercise

    exercise(tmp_path, monkeypatch)
