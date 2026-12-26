"""A truncated scheduler history needs evidence on both sides of a predecessor."""

from datetime import datetime, timedelta

from chess_coach.training import create_training_item, review_item
from chess_coach.unified_sessions import start
from tests.scheduled_review_bounds import _distractors
from tests.scheduled_review_cases import SOURCE, START, answer, client_for
from tests.scheduled_review_exclusions import result


def _other(db):
    return create_training_item(
        db, source_type="fixture", source_ref="between", skill="fixture", operation="execute"
    )


def _interleave(db, patch, item):
    other = _other(db)
    review_item(db, other, "again", reviewed_at=START)
    second = answer(db, patch, "B", START, item)
    when = START + timedelta(hours=1)
    answer(db, patch, "C", when, item)
    return other, datetime.fromisoformat(second["due"])


def _unknown(db, count):
    page = client_for(db.path)()
    assert "No comparable completions" in page and "/unified/" not in page
    assert "0 first reviews" in page and f"{count} unknown" in page


def interleaved(db, patch):
    first = answer(db, patch, "A", START)
    other, due = _interleave(db, patch, first["item_id"])
    assert datetime.fromisoformat(first["due"]) < START + timedelta(hours=1) < due
    _unknown(db, 3)
    # A becomes the sentinel, then disappears behind the intervening item.
    _distractors(db, 97)
    _unknown(db, 3)
    review_item(db, other, "again", reviewed_at=START + timedelta(hours=2))
    _unknown(db, 3)


def outside_owner(db, patch):
    # For identical start times the owner query sorts by attempt ID. B stays
    # visible while the tied session sorts just outside the first 100.
    item = answer(db, patch, "hidden", START)["item_id"]
    _interleave(db, patch, item)
    for index in range(98):
        start(db, attempt_id=f"extra-{index}", **(SOURCE | {"training": False}))
    _unknown(db, 2)
    _distractors(db, 98)
    page = result(db)
    assert page["limited"] and page["cutoff"] and page["receipts"] == 2
    _unknown(db, 2)


def manual_tie(db, patch):
    item = answer(db, patch, "earlier", START - timedelta(hours=1))["item_id"]
    review_item(db, item, "again", reviewed_at=START)
    _interleave(db, patch, item)
    _distractors(db, 98)
    _unknown(db, 3)


def unique_inside(db, patch):
    item = answer(db, patch, "A", START)["item_id"]
    answer(db, patch, "B", START + timedelta(minutes=1), item)
    third = answer(db, patch, "C", START + timedelta(hours=1), item)
    answer(db, patch, "D", datetime.fromisoformat(third["due"]), item)
    _distractors(db, 96)
    assert len(result(db)["pairs"]) == 3
    # A strictly earlier sentinel cannot prove B unique. B inside the
    # window does prove C unique, so D can still use C's saved due.
    review_item(db, _other(db), "again", reviewed_at=START + timedelta(hours=2))
    page = result(db)
    assert page["cutoff"] and page["unknown"] == 3 and page["first"] == 0
    (pair,) = page["pairs"]
    assert (pair["prior"], pair["attempt"], pair["early"]) == ("C", "D", False)
