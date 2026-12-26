"""Build repeat histories with one UTC clock and the real objective worker."""

from datetime import timedelta

from chess_coach import (
    training,
    unified_fork_schedule,
    unified_fork_worker,
    unified_session_state,
    web_views,
)
from chess_coach.objective_fork_contract import MISS_VERSION
from chess_coach.objective_worker import process
from chess_coach.training_review import _apply_review
from chess_coach.training_transaction import training_transaction
from chess_coach.unified_session_events import reveal, submit
from chess_coach.unified_sessions import start
from tests.fork_defense_schedule import Clock, count
from tests.objective_fork_support import SUBJECT


def first_answer(db, evidence, patch, origin, *, assisted=False):
    # Session, schedule, event, request, result and receipt timestamps all
    # use unified_session_state.now, including its already imported aliases.
    patch.setattr(Clock, "at", origin)
    patch.setattr(training, "datetime", Clock)
    patch.setattr(unified_session_state, "datetime", Clock)
    daily = web_views.daily_plan
    patch.setattr(web_views, "daily_plan", lambda db, **kw: daily(db, as_of=Clock.at, **kw))
    source = dict(
        subject=SUBJECT,
        source_type="own-game",
        version=MISS_VERSION,
        key=str(evidence),
        training=True,
    )
    start(db, attempt_id="owned-first", **source)
    Clock.at += timedelta(seconds=1)
    if assisted:
        reveal(db, "owned-first", SUBJECT, event_id="help")
    submit(db, "owned-first", SUBJECT, event_id="answer", move="b5c7" if assisted else "e7d6")
    return source


def repeat(db, source, patch, case, origin):
    if case in {"pending", "tie", "late", "settled_tie", "early", "micro_early", "intervening"}:
        _historical(db, source, patch, case, origin)
    else:
        Clock.at += timedelta(seconds=1)
        assert process(db, SUBJECT)["processed"] == 1
        Clock.at = origin + timedelta(seconds=61)
        start(db, attempt_id="owned-repeat", **source)
        _answer(db, patch, case, origin)
    assert count(db, "unified_training_completions") == 2
    assert count(db, "training_attempts") == {"help": 1, "intervening": 3}.get(case, 2)


def _answer(db, patch, case, origin):
    Clock.at = origin + timedelta(seconds={"imprecise": 120, "fraction": 62.123456}.get(case, 62))
    with patch.context() as event:
        if case == "imprecise":
            event.setattr("chess_coach.unified_session_apply.now", lambda: "2025-01-01T12:02+00:00")
        submit(db, "owned-repeat", SUBJECT, event_id="answer", move="b5d6")
    Clock.at += timedelta(seconds=1)
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}


def _historical(db, source, patch, case, origin):
    # Only the overlap and early histories predate admission checks. Keep
    # enrollment, move verification, FSRS and both linked receipts intact.
    def open_repeat():
        seconds = {"early": 3, "micro_early": 60.999999}.get(case, 61)
        Clock.at = origin + timedelta(seconds=seconds)
        start(db, attempt_id="owned-repeat", **source)

    with patch.context() as old:
        old.setattr(unified_fork_schedule, "admit", lambda *a, **kw: None)
        old.setattr(unified_fork_schedule, "authorize", lambda *a: None)
        _settle(db, old, case, origin, open_repeat)
        if case == "intervening":
            # Run the original scheduler in its normal transaction, before
            # the public manual-review entry point excluded execution cards.
            Clock.at = origin.replace(microsecond=0) + timedelta(seconds=10)
            card = db.connection.execute("SELECT item_id FROM training_attempts").fetchone()[0]
            with training_transaction(db):
                _apply_review(db, card, "again", reviewed_at=Clock.at)
        if case not in {"pending", "tie", "late"}:
            open_repeat()
        _answer(db, old, case, origin)


def _settle(db, patch, case, origin, open_repeat):
    finish = unified_fork_worker.finish_objective

    def settle(*args):
        open_repeat()
        Clock.at = origin + timedelta(seconds=61 if case == "tie" else 61.25)
        finish(*args)

    with patch.context() as worker:
        Clock.at = origin + timedelta(seconds=61 if case == "settled_tie" else 2)
        if case in {"pending", "tie"}:
            worker.setattr(unified_fork_worker, "finish_objective", settle)
        if case == "late":
            open_repeat()
            Clock.at = origin + timedelta(seconds=61.25)
        assert process(db, SUBJECT)["processed"] == 1
