"""Create overlapping practice histories through the normal session and worker paths."""

from contextlib import closing, contextmanager
from datetime import datetime, timedelta

from chess_coach import fork_game_trend_scan, training, unified_fork_schedule, unified_session_state
from chess_coach.ingest import ingest_pgn
from chess_coach.objective_fork_contract import MISS_VERSION
from chess_coach.objective_worker import process
from chess_coach.training_review import _apply_review
from chess_coach.training_transaction import training_transaction
from chess_coach.unified_session_events import submit
from chess_coach.unified_sessions import start
from tests.fork_repeat_workflow import START, game
from tests.objective_fork_support import SUBJECT, owned_fork


@contextmanager
def history(root, patch, case, order):
    data = root / ".runtime" / "data"
    data.mkdir(parents=True)
    db, evidence = owned_fork(data / "practice.sqlite", patch, "f6g5")
    with closing(db):
        # These concurrent starts predate the single-attempt guard. Restore
        # current admission and grading before importing, scanning or reading.
        with patch.context() as old:
            old.setattr(unified_fork_schedule, "admit", lambda *a, **kw: None)
            old.setattr(unified_fork_schedule, "authorize", lambda *a: None)
            _overlap(db, evidence, old, case, order)
        # Give the reader a real, distinct, checked game after both answers.
        # Overlapping practice must still withhold the later example.
        assert ingest_pgn(db, game("12:01:05", "different"))["games"] == 1
        fork_game_trend_scan.run(db, SUBJECT, root)
        yield db


def _overlap(db, evidence, patch, case, order):
    class Clock(datetime):
        at = START

        @classmethod
        def now(cls, tz=None):
            return cls.at

    # All aliases of session_state.now, including enrollment and completion,
    # see the same clock. Restore real time before rendering any page.
    with patch.context() as clock:
        clock.setattr(unified_session_state, "datetime", Clock)
        clock.setattr(training, "datetime", Clock)
        source = dict(
            subject=SUBJECT, source_type="own-game", version=MISS_VERSION, key=str(evidence)
        )
        for index, attempt in enumerate(sorted(order)):
            Clock.at = START + timedelta(seconds=0 if case == "lexical" else index)
            start(db, attempt_id=attempt, training=True, **source)
            if case == "cutoff" and index == 0:
                # z sorts just beyond a at the same timestamp.
                start(db, attempt_id="z", **source)
        _settle(db, Clock, case, order)
        if case == "cutoff":
            # Keep b and a inside the 200 rows, with z as the sentinel.
            for index in range(198):
                start(db, attempt_id=f"rehearsal-{index}", **source)


def _settle(db, clock, case, order):
    for index, attempt in enumerate(order):
        clock.at = START + timedelta(seconds=10 + 3 * index)
        move, outcome = ("e7d6", "incorrect") if index == 0 else ("b5d6", "correct")
        submit(db, attempt, SUBJECT, event_id="answer", move=move)
        clock.at += timedelta(seconds=1)
        assert process(db, SUBJECT)["outcomes"] == {outcome: 1}
        if case == "manual" and index == 0:
            clock.at += timedelta(seconds=1)
            item = db.connection.execute("SELECT item_id FROM training_attempts").fetchone()[0]
            # Recreate the old intervening manual grade with the real scheduler.
            with training_transaction(db):
                _apply_review(db, item, "again", reviewed_at=clock.at)
