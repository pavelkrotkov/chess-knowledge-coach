"""Read scheduled defenses through the real file-backed timing panel."""

import re
from contextlib import closing
from datetime import datetime

from chess_coach import training, unified_session_state, web_views
from chess_coach.evidence_review import review_evidence
from chess_coach.objective_worker import process
from chess_coach.unified_training_complete import complete
from tests.fork_defense_history import grade
from tests.fork_defense_schedule import (
    LEARNER,
    LIBRARY,
    START,
    Clock,
    browser,
    check_rows,
    count,
    forms,
    get,
    play,
    post,
    scheduled,
)
from tests.test_objective_fork_defense import fixture


def _timing(db, client):
    # A separate Flask connection must not change the database while
    # resolving the owned source or publishing the timing section.
    version = "PRAGMA data_version"
    before = db.connection.execute(version).fetchone()[0]
    page = get(client, "/plan/captures")
    assert db.connection.execute(version).fetchone()[0] == before
    return page.split('id="review-timing">', 1)[1].split("</section>", 1)[0]


def _pair(db, source, patch):
    client = browser(db)
    (offer,) = scheduled(client, LIBRARY)
    first = grade(db, client, offer)
    saved = complete(db, first.split("/")[-1], LEARNER)
    patch.setattr(Clock, "at", datetime.fromisoformat(saved["due"]))
    (repeat,) = scheduled(client)
    second = grade(db, client, repeat)
    check_rows(db, source)

    page = _timing(db, client)
    assert "1 comparable completion" in page
    assert "0 before due and 1 on or after due" in page
    assert "1 first review, 0 assisted without a schedule update, 0 unknown" in page
    assert f"Fork · {saved['due']}" in page
    links = re.findall(r'href="(/unified/[^"]+)"', page)
    assert links == [second, first]
    foreign = browser(db, "fixture_other")
    for url in links:
        assert "Next review:" in get(client, url)
        get(foreign, url, 404)

    review_evidence(db, source, decision="reject", actor="fixture")
    _unknown(db, client, 2)


def _unknown(db, client, receipts):
    page = _timing(db, client)
    assert f"Completion receipts · {receipts}." in page
    assert f"{receipts} unknown." in page
    assert "/unified/" not in page


def _assisted(db, source, patch):
    client = browser(db)
    (offer,) = scheduled(client, LIBRARY)
    url = post(client, START, offer)
    query = "SELECT due FROM training_items"
    due = db.connection.execute(query).fetchone()[0]
    (hint,) = forms(get(client, url), "/unified/hint")
    post(client, "/unified/hint", hint)
    move = play(client, url)
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    receipt = complete(db, move["attempt"], LEARNER)
    assert receipt["rating"] is receipt["evidence_id"] is None
    assert count(db, "training_attempts") == 0
    assert receipt["due"] == due == db.connection.execute(query).fetchone()[0]
    assert "0 first reviews, 1 assisted without a schedule update, 0 unknown" in _timing(db, client)

    # No observation exists here. Only the policy can reject the wrong
    # operation on this item, even though execute is valid for other forks.
    db.connection.execute("UPDATE training_items SET operation='execute'")
    db.connection.commit()
    _unknown(db, client, 1)


def _wrong_observation(db, source, patch):
    client = browser(db)
    (offer,) = scheduled(client, LIBRARY)
    url = grade(db, client, offer)
    receipt = complete(db, url.split("/")[-1], LEARNER)
    assert "1 first review," in _timing(db, client)
    # Leave the original game evidence and the scheduled item intact.
    db.connection.execute(
        "UPDATE evidence_mappings SET operation='execute' WHERE id=?", (receipt["evidence_id"],)
    )
    db.connection.commit()
    _unknown(db, client, 1)


def verify(tmp_path, monkeypatch):
    # The shared in-memory fixture cannot be reopened by the read-only URI.
    plan = web_views.daily_plan
    for case in (_pair, _assisted, _wrong_observation):
        with monkeypatch.context() as patch:
            try:
                patch.setattr(unified_session_state, "datetime", Clock)
                patch.setattr(training, "datetime", Clock)
                patch.setattr(
                    web_views, "daily_plan", lambda db, **kw: plan(db, as_of=Clock.at, **kw)
                )
                db, source = fixture(tmp_path / f"defense{case.__name__}.sqlite", patch)
                with closing(db):
                    case(db, source, patch)
            except Exception as error:
                error.add_note(f"Defense timing {case.__name__}")
                raise
