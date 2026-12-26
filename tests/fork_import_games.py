"""Play the same synthetic fork through both real ingestion routes."""

import sys
from argparse import Namespace
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import chess.engine
import chess.pgn

from chess_coach import mastery_time
from chess_coach.cli_commands_games import handle_ingest_pgn
from chess_coach.fork_detector import process_decision
from chess_coach.ingest import ingest_pgn
from chess_coach.lichess_import import import_records
from chess_coach.pipeline_config import PipelineConfig
from chess_coach.pipeline_inputs import engine_identity, game_input
from chess_coach.pipeline_work import run_analysis
from tests.objective_fork_support import FEN, SUBJECT, ForkEngine, _mirror

SITE = "https://lichess.org/AbCd1234"
OTHER = "https://lichess.org/AbCd1235"


@dataclass(frozen=True)
class Game:
    day: int
    site: str = SITE
    black: bool = False
    opponent: str = "fixture_opponent"
    sync: bool = False
    override: bool = False
    moves: str = "f6g5 e8d7"
    game_id: str = ""
    claims: tuple[tuple[str, str], ...] = ()


def _pgn(spec):
    board = chess.Board(FEN)
    if spec.black:
        board = board.mirror()
    game = chess.pgn.Game.from_board(board)
    game.headers.update(
        Site=spec.site,
        White=spec.opponent if spec.black else SUBJECT,
        Black=SUBJECT if spec.black else spec.opponent,
        Result="1/2-1/2",
        UTCDate=f"2026.12.{spec.day:02}",
        UTCTime="12:00:00",
    )
    if spec.game_id:
        game.headers["GameId"] = spec.game_id
    node = game
    for uci in spec.moves.split():
        move = board.parse_uci(_mirror(uci) if spec.black else uci)
        node = node.add_variation(move)
        board.push(move)
    return _with_claims(game, spec.claims)


def _with_claims(game, claims):
    # The normal PGN writer is a mapping. Supply repeated tags in the
    # actual import text, without also emitting a default Site in that case.
    if any(name == "Site" for name, _ in claims):
        del game.headers["Site"]
    extra = "".join(
        f"\n%{value}" if name == "%" else f'\n[{name} "{value}"]' for name, value in claims
    )
    return str(game).replace("\n\n", extra + "\n\n", 1)


def _local(db, spec, raw):
    if spec.override:
        assert ingest_pgn(db, raw, raw_pgn_override=raw)["games"] == 1
    else:
        path = Path(db.path).with_suffix(".pgn")
        path.write_text(raw, encoding="utf-8")
        handle_ingest_pgn(db, Namespace(path=path))


def _import(db, spec):
    raw = _pgn(spec)
    # The sync route owns a window transaction in production. Use its real
    # importer with an invented completed PGN and no provider transport.
    if spec.sync:
        with db.connection:
            db.connection.execute("BEGIN IMMEDIATE")
            assert import_records(db, [raw])["games"] == 1
    else:
        _local(db, spec, raw)
    if spec.claims:
        assert (
            db.connection.execute("SELECT pgn FROM games ORDER BY id DESC LIMIT 1").fetchone()[0]
            == raw
        )


def add(db, patch, spec):
    _import(db, spec)
    # The extended game has an extra ply. Find each actual source by game
    # and ply instead of assuming a fixed stride through position IDs.
    game, position = db.connection.execute(
        "SELECT game_id,id FROM positions WHERE ply=1 ORDER BY id DESC LIMIT 1"
    ).fetchone()
    patch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda _: ForkEngine(mirrored=spec.black))
    config = PipelineConfig(
        learner=SUBJECT, engine_path=sys.executable, nodes=100, deep_enabled=False
    )
    analysis = run_analysis(db, game, game_input(db, game), config, engine_identity(sys.executable))
    assert analysis["status"] == "complete"
    result = process_decision(db, position, SUBJECT)
    assert result["outcome"] == "failure"
    return result["evidence_ids"][0]


def clock(patch, day):
    # Both the plan request and coaching cutoff consult the mastery clock.
    # The cross-import fixture needs a later cutoff for its Dec 13 game.
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, day, 18, tzinfo=UTC).astimezone(tz)

    patch.setattr(mastery_time, "datetime", Fixed)
