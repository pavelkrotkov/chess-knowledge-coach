"""Check the exact review boundary and preserve the original learning receipt."""

from datetime import datetime, timedelta

import pytest

from chess_coach.objective_worker import process
from chess_coach.unified_session_events import show, submit
from chess_coach.unified_sessions import start
from tests.promotion_forms import _clock, _daily, _forms, _get, _play, _post
from tests.promotion_retry import _forced_retry, _interrupt, _retry_grade
from tests.test_objective_promotion import SUBJECT, VERSION, begin


def _reopen(db, first, second, patch, attempt, immediate):
    due = datetime.fromisoformat(immediate["due"])
    item = immediate["item_id"]
    opts = dict(
        subject=SUBJECT, source_type="public", version=VERSION, key="direct-white", training=True
    )
    _before_due(db, first, patch, due, item, opts)
    _clock(patch, due)
    form = _daily(first, "direct-white")
    assert form["item_id"] == str(item)
    url = _post(first, "start", form)
    assert url != "/unified/" + attempt
    assert _post(second, "start", _daily(second, "direct-white")) == url
    _wrong_binding(db, item, opts)
    answer = _play(first, url, "a7a8r")
    _interrupt(db, patch)
    _retry_grade(db, second, url, attempt, answer, immediate)
    _post(first, "start", form, 400)
    _forced_retry(db, first, second, patch, due + timedelta(seconds=2))


def _before_due(db, first, patch, due, item, opts):
    from chess_coach.training import review_item

    # Daily uses Julian days for indexing, then an exact UTC comparison.
    # Neither a fresh start without an item ID nor a manual grade can skip it.
    _clock(patch, due - timedelta(microseconds=1))
    assert not any(f.get("key") == "direct-white" for f in _forms(_get(first, "/plan"), "start"))
    for values in ({}, {"item_id": item}):
        with pytest.raises(ValueError, match="not due"):
            start(db, attempt_id="early", **opts, **values)
    with pytest.raises(ValueError):
        review_item(db, item, "good", reviewed_at=due)
    begin(db, "direct-white", "rehearsal")
    submit(db, "rehearsal", SUBJECT, event_id="answer", move="a7a8r")
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    assert "learning" not in show(db, "rehearsal", SUBJECT)


def _wrong_binding(db, item, opts):
    with pytest.raises(ValueError):
        start(db, attempt_id="alias", **(opts | {"subject": "Fixture_Learner"}))
    with pytest.raises(ValueError):
        start(db, attempt_id="wrong-source", item_id=item, **(opts | {"key": "direct-black"}))
    with pytest.raises(ValueError):
        start(db, attempt_id="wrong-snapshot", expected_snapshot="0" * 64, **opts)
