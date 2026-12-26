"""Successive real enrollments and immutable receipts for one synthetic direct prompt."""

import re
from datetime import UTC, datetime, timedelta

from chess_coach.db import Database
from chess_coach.unified_session_events import hint, submit
from chess_coach.unified_sessions import start
from chess_coach.web import create_app

ORIGIN = "https://coach.invalid"
START = datetime(2025, 1, 2, 23, 55, tzinfo=UTC)
OWNER = "timing-fixture"
SOURCE = dict(
    subject=OWNER,
    source_type="corpus",
    version="ready-mate",
    key="ready-mate",
    goal="mate_in_one",
    training=True,
)


def answer(db, patch, name, when, item=None, *, guided=False):
    # Drive the normal scheduler. Delay receipt persistence to distinguish the
    # accepted answer clock even for the review one second before due.
    for module in ("unified_sessions", "unified_training_enroll", "unified_session_apply"):
        patch.setattr("chess_coach." + module + ".now", when.isoformat)
    patch.setattr(
        "chess_coach.unified_training_receipt.now", (when + timedelta(seconds=5)).isoformat
    )
    start(db, attempt_id=name, item_id=item, **SOURCE)
    if guided:
        hint(db, name, SOURCE["subject"], event_id="hint")
    return submit(db, name, SOURCE["subject"], event_id="answer", move="c5c8")["learning"]


def app_for(path, subject=OWNER, root=None):
    return create_app(
        project_root=root,
        db_path=path,
        subject=subject,
        actor="operator",
        corpus="ready-mate",
        login="fixture",
        origin=ORIGIN,
    )


def client_for(path, subject=OWNER, root=None):
    client = app_for(path, subject, root).test_client()

    def read(url="/plan/captures", status=200):
        result = client.get(url, base_url=ORIGIN, headers={"Tailscale-User-Login": "fixture"})
        assert result.status_code == status, url
        return result.get_data(as_text=True)

    return read


def _sequence(db, patch, equal="equal"):
    first = answer(db, patch, "initial", START)
    item = first["item_id"]
    assisted = answer(db, patch, "guided", START + timedelta(minutes=1), item, guided=True)
    assert assisted["rating"] is None and assisted["due"] == first["due"]
    due = first["due"]
    dates = []
    for name, delta in ((equal, 0), ("early", -1), ("late", 1)):
        when = datetime.fromisoformat(due) + timedelta(seconds=delta)
        due = answer(db, patch, name, when, item)["due"]
        dates.append(when)
    return dates


def _links(read, page):
    # Each comparison links both the accepted answer and the preceding
    # receipt. Check order and follow each distinct destination.
    links = re.findall(r'href="(/unified/[^"]+)"', page)
    assert links == [
        "/unified/" + key for key in ("late", "early", "early", "equal", "equal", "initial")
    ]
    for link in set(links):
        assert "Next review:" in read(link), link


def observed(db, patch):
    dates = _sequence(db, patch)
    read = client_for(db.path)
    before = db.connection.execute("PRAGMA data_version").fetchone()[0]
    page = read()
    assert "No usable capture source" in page
    assert f"3 comparable completions from {dates[0].date()} through {dates[-1].date()}" in page
    assert "1 before due and 2 on or after due" in page
    assert "Recent practice sessions inspected · 5. Completion receipts · 5" in page
    assert "1 first review, 1 assisted without a schedule update, 0 unknown" in page
    _links(read, page)
    assert db.connection.execute("PRAGMA data_version").fetchone()[0] == before


def _privacy(db, patch):
    dates = _sequence(db, patch)
    read = client_for(db.path)
    page = read()
    for name, when in zip(("equal", "early", "late"), dates, strict=True):
        assert f'href="/unified/{name}">Mate in one · {when.isoformat()}' in page
    # This spelling has the same normalized item owner, but no sessions.
    other = client_for(db.path, "Timing-Fixture")()
    assert "Timing is unknown" in other and "/unified/" not in other


def verify(seed, tmp_path, monkeypatch):
    # Each case gets the untouched ready corpus, a private database and its own
    # clock, so no review or patched producer can leak into another workflow.
    from tests.scheduled_review_addresses import addresses, literal, slash
    from tests.scheduled_review_boundary import (
        interleaved,
        manual_tie,
        outside_owner,
        unique_inside,
    )
    from tests.scheduled_review_bounds import bounded, cutoff
    from tests.scheduled_review_deadline import caller, final_read, initial_read, locked
    from tests.scheduled_review_exclusions import changed, intervening, malformed, tied
    from tests.scheduled_review_owned import owned
    from tests.scheduled_review_snapshot import deadline, unavailable, version_change

    for case in (
        observed,
        literal,
        slash,
        addresses,
        caller,
        locked,
        initial_read,
        final_read,
        _privacy,
        intervening,
        tied,
        interleaved,
        outside_owner,
        manual_tie,
        unique_inside,
        changed,
        malformed,
        deadline,
        version_change,
        unavailable,
        cutoff,
        bounded,
    ):
        db = Database(tmp_path / (case.__name__ + ".sqlite"))
        try:
            seed.connection.backup(db.connection)
            with monkeypatch.context() as patch:
                case(db, patch)
        except Exception as exc:
            raise AssertionError(case.__name__) from exc
        finally:
            db.close()
    owned(tmp_path, monkeypatch)
