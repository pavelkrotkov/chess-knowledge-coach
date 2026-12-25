"""Build a sparse corpus, graded attempts and out-of-window history."""

from datetime import UTC, datetime, timedelta

import chess

from chess_coach import objective_fork_judge
from chess_coach.fork_progress_report import report
from chess_coach.objective_worker import process
from chess_coach.related_fork_assessment_finder import find
from chess_coach.related_fork_assessment_start import start
from chess_coach.unified_session_events import reveal, submit
from tests.objective_fork_support import SUBJECT


def seed(db, evidence, monkeypatch):
    db.connection.execute(
        "INSERT INTO puzzle_corpora(version,source,checksum,state) VALUES('progress','fixture','checksum','staging')"
    )
    corpus = db.connection.execute("SELECT id FROM puzzle_corpora").fetchone()[0]
    # Encode each index in spare pawns so all twenty prompts are distinct.
    for index in range(20):
        board = chess.Board("b3k3/4B2p/5K2/1N3b2/8/8/8/8 b - - 0 1")
        for bit, square in enumerate((chess.A2, chess.B2, chess.D2, chess.E2, chess.F2)):
            if index & (1 << bit):
                board.set_piece_at(square, chess.Piece(chess.PAWN, chess.WHITE))
        key = f"synthetic-{index:02}"
        db.connection.execute(
            """INSERT INTO puzzles(puzzle_id,corpus_id,fen,source,solution,rating,rating_deviation,themes_json,objective)
            VALUES(?,?,?,'https://example.invalid','h7h6 b5c7 e8d7 c7a8',1200,80,'["fork"]','unknown')""",
            (key, corpus, board.fen()),
        )
        db.connection.execute("INSERT INTO puzzle_themes VALUES(?,?,'fork',1200)", (corpus, key))
    db.connection.execute("UPDATE puzzle_corpora SET state='ready' WHERE id=?", (corpus,))
    db.connection.commit()
    secret = b"synthetic-secret"
    assert report(db, SUBJECT, "progress")["status"] == "sparse"

    for index in range(20):
        _attempt(db, evidence, monkeypatch, secret, index)
    return _history(db)


def _attempt(db, evidence, monkeypatch, secret, index):
    selected = find(db, SUBJECT, evidence, "progress", secret)
    assert selected and selected["items"], index
    attempt = f"progress-{index:02}"
    start(
        db,
        attempt_id=attempt,
        subject=SUBJECT,
        evidence_id=evidence,
        corpus_version="progress",
        reference=selected["items"][0]["reference"],
        secret=secret,
    )
    if index == 1:
        reveal(db, attempt, SUBJECT, event_id="reveal")
    move = "b5a3" if index < 8 or index == 19 else "b5c7"
    submit(db, attempt, SUBJECT, event_id="answer", move=move)
    # Leave the final grade pending until the report has observed it.
    if index == 19:
        return
    with monkeypatch.context() as patch:
        # One unresolved proof in each ten-attempt group.
        if index in (8, 18):
            patch.setattr(objective_fork_judge, "fork_proof", lambda *_args: None)
        process(db, SUBJECT)


def _history(db):
    # Unrelated sessions do not consume the report's candidate window.
    original = dict(
        db.connection.execute(
            "SELECT * FROM unified_sessions WHERE attempt_id='progress-00'"
        ).fetchone()
    )
    columns = list(original)
    unrelated = {
        **original,
        "source_type": "public",
        "objective": "legal_line",
        "prompt_fen": chess.STARTING_FEN,
        "started_at": "2000-01-01T00:00:00+00:00",
    }
    db.connection.executemany(
        "INSERT INTO unified_sessions ("
        + ",".join(columns)
        + ") VALUES ("
        + ",".join("?" for _ in columns)
        + ")",
        [
            tuple(({**unrelated, "attempt_id": f"unrelated-{i}"})[column] for column in columns)
            for i in range(205)
        ],
    )

    _legacy(db, unrelated, original, columns)
    _other_attempts(db, original, columns)
    db.connection.commit()
    return original


def _legacy(db, unrelated, original, columns):
    # Repeated synthetic prompts stay out of matching, even beyond the window.
    legacy = {
        **unrelated,
        "source_type": "corpus",
        "objective": "execute_named_fork",
        "source_version": "progress",
        "provenance_json": original["provenance_json"],
    }
    # Tie 25 starts to force pagination across a shared timestamp.
    start_time = datetime(2001, 1, 1, tzinfo=UTC)
    db.connection.executemany(
        "INSERT INTO unified_sessions ("
        + ",".join(columns)
        + ") VALUES ("
        + ",".join("?" for _ in columns)
        + ")",
        [
            tuple(
                (
                    {
                        **legacy,
                        "attempt_id": f"legacy-{i}",
                        "started_at": (
                            start_time + timedelta(seconds=2 if 2 <= i < 27 else i)
                        ).isoformat(),
                    }
                )[column]
                for column in columns
            )
            for i in range(181)
        ],
    )


def _other_attempts(db, original, columns):
    # Bracket the real sample with an older corpus and a duplicate prompt.
    prior = {
        **original,
        "attempt_id": "prior-old-corpus",
        "source_version": "old-corpus",
        "prompt_fen": chess.STARTING_FEN,
        "started_at": "1999-01-01T00:00:00+00:00",
    }
    db.connection.execute(
        "INSERT INTO unified_sessions ("
        + ",".join(columns)
        + ") VALUES ("
        + ",".join("?" for _ in columns)
        + ")",
        tuple(prior[column] for column in columns),
    )
    duplicate = {**original, "attempt_id": "duplicate", "started_at": "2099-01-01T00:00:00+00:00"}
    db.connection.execute(
        "INSERT INTO unified_sessions ("
        + ",".join(columns)
        + ") VALUES ("
        + ",".join("?" for _ in columns)
        + ")",
        tuple(duplicate[column] for column in columns),
    )
