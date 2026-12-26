import io
from argparse import Namespace
from contextlib import closing

import chess.pgn
import pytest

from chess_coach.cli_commands_games import handle_ingest_pgn
from chess_coach.db import Database
from chess_coach.fork_import_headers import HEADER_LIMIT
from chess_coach.fork_import_identity import read
from chess_coach.ingest import ingest_pgn

PGN = """[Event "Test"]
[Site "Local"]
[Date "2026.01.01"]
[Round "1"]
[White "Alice"]
[Black "Bob"]
[Result "1-0"]
[TimeControl "300+3"]
[WhiteElo "1500"]
[BlackElo "1450"]

1. e4 {[%clk 0:05:00]} e5 {[%clk 0:05:00]} 2. Nf3 {[%clk 0:04:58]} Nc6 {[%clk 0:04:59]} 1-0
"""


def test_ingest_preserves_game_metadata_moves_and_clocks(tmp_path):
    _check_local_batch(tmp_path)
    _check_sole_claims(tmp_path)
    _check_prefix_boundary()
    db = Database(tmp_path / "coach.sqlite")
    db.initialize()

    result = ingest_pgn(db, PGN)

    assert result == {"games": 1, "positions": 4}
    game = db.connection.execute("SELECT white, black, result, time_control FROM games").fetchone()
    assert tuple(game) == ("Alice", "Bob", "1-0", "300+3")
    moves = db.connection.execute(
        "SELECT ply, san, clock_seconds FROM positions ORDER BY ply"
    ).fetchall()
    assert [tuple(row) for row in moves] == [
        (1, "e4", 300.0),
        (2, "e5", 300.0),
        (3, "Nf3", 298.0),
        (4, "Nc6", 299.0),
    ]


def _check_local_batch(tmp_path):
    # The first and last games should still use normal serialization, even
    # when agreeing aliases appear more than once in the submitted score.
    first = PGN.replace("Local", "https://lichess.org/AbCd1234")
    alias = '[Site "https://lichess.org/AbCd1234abcd/white"]\n'
    repeated = first.replace("[Site", alias + "[Site")
    last = first.replace("AbCd1234", "AbCd1235")
    conflict = last.replace("[Site", alias + "[Site") + "\n"
    # If a long ignored comment hides a claim beyond the prefix, the
    # normalized score would look like a clean, independent second game.
    padding = "%" + "x" * HEADER_LIMIT + "\n"
    oversized = conflict.replace("[Site", padding + "[Site", 1)
    batch = repeated + "\n" + conflict + oversized + last
    with closing(Database(":memory:")) as db:
        db.initialize()
        _check_rollback(db, conflict, last)
        path = tmp_path / "batch.pgn"
        path.write_text(batch, encoding="utf-8")
        handle_ingest_pgn(db, Namespace(path=path))
        _check_records(db, first, conflict, oversized, last)
        assert ingest_pgn(db, batch) == {"games": 0, "positions": 0}


def _check_sole_claims(tmp_path):
    site = '[Site "https://lichess.org/AbCd1234"]'
    link = '[lInK "https://lichess.org/AbCd1234abcd/black"]'
    unknown = '[Site "?"]'
    local = '[lInK "Local"]'
    # Only preserve raw text when the last values lose the entire claim.
    cases = (
        ([site, unknown], True, "AbCd1234"),
        ([unknown, site], False, "AbCd1234"),
        ([unknown, link, link, local], True, "AbCd1234"),
        ([unknown, local, link], False, "AbCd1234"),
        ([site, unknown, link], False, "AbCd1234"),
        ([unknown, link, local, '[GameId "AbCd1234"]'], False, "AbCd1234"),
        ([site, '[site "?"]'], False, "AbCd1234"),
        ([site, unknown, link, local], True, "AbCd1234"),
        ([unknown, local], False, None),
    )
    records = []
    expected = []
    for index, (tags, preserve, _) in enumerate(cases):
        raw = PGN.replace("Test", str(index)).replace('[Site "Local"]', "\n".join(tags)) + "\n"
        records.append(raw)
        expected.append(raw if preserve else str(chess.pgn.read_game(io.StringIO(raw))))
    path = tmp_path / "claims.pgn"
    batch = "".join(records)
    path.write_text(batch, encoding="utf-8")
    with closing(Database(":memory:")) as db:
        db.initialize()
        handle_ingest_pgn(db, Namespace(path=path))
        rows = db.connection.execute("SELECT id, pgn FROM games ORDER BY id").fetchall()
        assert [row["pgn"] for row in rows] == expected
        assert [read(db, row["id"]).provider for row in rows] == [case[2] for case in cases]
        assert ingest_pgn(db, batch) == {"games": 0, "positions": 0}


def _check_rollback(db, conflict, last):
    with pytest.raises(ValueError, match="invalid PGN"):
        ingest_pgn(db, conflict + last.replace("Nf3", "Ke3"))
    with pytest.raises(ValueError, match="override supports one game"):
        ingest_pgn(db, conflict + last, raw_pgn_override=conflict)
    assert not db.connection.in_transaction
    assert not db.connection.execute("SELECT 1 FROM games").fetchall()
    assert not db.connection.execute("SELECT 1 FROM positions").fetchall()


def _check_records(db, first, conflict, oversized, last):
    rows = db.connection.execute("SELECT pgn FROM games ORDER BY id")
    assert [row[0] for row in rows] == [
        str(chess.pgn.read_game(io.StringIO(first))),
        conflict,
        oversized,
        str(chess.pgn.read_game(io.StringIO(last))),
    ]
    assert db.connection.execute("SELECT COUNT(*) FROM positions").fetchone()[0] == 16
    with pytest.raises(ValueError, match="competing game IDs"):
        read(db, 2)
    with pytest.raises(ValueError, match="headers exceed limit"):
        read(db, 3)


def _check_prefix_boundary():
    # Keep exact offsets in the stored score, including a multibyte prefix
    # whose byte length differs from the character limit.
    clean = PGN.replace("Local", "https://lichess.org/AbCd1235").replace("Test", "Échec ♞ 🐴")
    head, moves = clean.split("1. e4")
    padding = "%" + "x" * (HEADER_LIMIT - len(head) - 2)
    exact = head + padding + "\n1. e4" + moves
    over = head + padding + "x\n1. e4" + moves
    hidden = head + padding + "x\x00\n" + '[Link "https://lichess.org/AbCd1234"]\n\n1. e4' + moves
    long = clean.replace("1. e4", "1. e4 {" + "x" * 75000 + "}")
    with closing(Database(":memory:")) as db:
        db.initialize()
        for raw in (clean, exact, over, hidden, long):
            assert ingest_pgn(db, raw, raw_pgn_override=raw)["games"] == 1
        for game in (1, 2, 5):
            assert read(db, game).provider == "AbCd1235"
        with pytest.raises(ValueError, match="headers exceed limit"):
            read(db, 3)
        with pytest.raises(ValueError, match="incomplete game prefix"):
            read(db, 4)
