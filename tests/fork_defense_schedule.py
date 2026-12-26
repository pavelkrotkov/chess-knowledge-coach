"""Exercise the rendered anchored-defense workflow against a shared in-memory DB."""

import json
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from html import unescape
from io import StringIO

import pytest

from chess_coach import training, unified_capture_completion, unified_session_state, web_views
from chess_coach.evidence_review import review_evidence
from chess_coach.mastery_unified_training import training_context
from chess_coach.objective_fork_defense_contract import VERSION
from chess_coach.objective_worker import process
from chess_coach.unified_training_complete import complete
from chess_coach.unified_training_item import source_ref
from chess_coach.web import create_app
from tests.test_objective_fork_defense import LEARNER, fixture

BASE = "https://coach.invalid"
HEADERS = {"Tailscale-User-Login": "fixture-login"}
LIBRARY = "/library?family=fork-defense"
PLAN = "/plan?goal=fork&limit=5"
START = "/unified/start"
MOVE = "/unified/move"
GAMES = "/game-samples/knight-forks"


class Clock(datetime):
    at = datetime(2026, 12, 12, 12, tzinfo=UTC)

    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz)


def setup(patch):
    connect = sqlite3.connect
    path = "file:anchored-test?mode=memory&cache=shared"

    def memory(name, *args, **kwargs):
        if str(name) == path:
            kwargs["uri"] = True
        return connect(name, *args, **kwargs)

    patch.setattr(sqlite3, "connect", memory)
    patch.setattr("chess_coach.analysis_transaction.TemporaryFile", lambda **kw: StringIO())
    patch.setattr(unified_session_state, "datetime", Clock)
    patch.setattr(training, "datetime", Clock)
    plan = web_views.daily_plan
    patch.setattr(web_views, "daily_plan", lambda db, **kw: plan(db, as_of=Clock.at, **kw))
    db, evidence = fixture(path, patch)
    return db, evidence


def browser(db, subject=LEARNER):
    app = create_app(
        db_path=db.path,
        subject=subject,
        actor="fixture",
        corpus="fixture",
        login="fixture-login",
        origin=BASE,
    )
    app.testing = True
    return app.test_client()


def get(client, url, status=200):
    response = client.get(url, base_url=BASE, headers=HEADERS)
    assert response.status_code == status
    return response.get_data(as_text=True)


def forms(page, action):
    return [
        {k: unescape(v) for k, v in re.findall(r'name="([^"]+)" value="([^"]*)"', body)}
        for body in re.findall(f'<form method="post" action="{action}">(.*?)</form>', page, re.S)
    ]


def scheduled(client, url=PLAN):
    return [
        f
        for f in forms(get(client, url), START)
        if f.get("version") == VERSION and f.get("training") == "1"
    ]


def post(client, url, data, status=303):
    response = client.post(url, base_url=BASE, headers=HEADERS | {"Origin": BASE}, data=data)
    assert response.status_code == status
    return response.location


def count(db, table):
    return db.connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def check_open(db, client, url, stale, label):
    library = get(client, LIBRARY)
    assert f'href="{url}">{label}</a>' in library
    assert not scheduled(client, LIBRARY) and not scheduled(client)
    post(client, START, stale, 400)
    assert count(db, "unified_training_enrollments") == 1
    assert count(db, "training_items") == 1 and count(db, "unified_sessions") == 1


def play(client, url, move="a1b1"):
    (form,) = forms(get(client, url), MOVE)
    assert post(client, MOVE, form | {"move": move}) == url
    assert "Verification queued" in get(client, url)
    return form


def round_trip(db, evidence, patch):
    client = browser(db)
    games = get(client, GAMES)
    (first,) = scheduled(client, LIBRARY)
    assert first["key"] == str(evidence)
    post(client, START, first | {"item_id": "999"}, 400)
    foreign = browser(db, "fixture_other")
    get(foreign, LIBRARY)
    with foreign.session_transaction(base_url=BASE) as session:
        csrf = session["csrf"]
    post(foreign, START, first | {"csrf": csrf}, 400)
    assert count(db, "unified_sessions") == count(db, "training_items") == 0
    one = post(client, START, first)
    check_open(db, client, one, first, "Resume scheduled defense")
    move = play(client, one)
    check_open(db, client, one, first, "Check pending defense")
    with pytest.raises(ValueError):
        complete(db, move["attempt"], LEARNER)
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    assert process(db, LEARNER)["processed"] == 0
    assert count(db, "unified_training_completions") == 1
    with pytest.raises(ValueError):
        complete(db, move["attempt"], LEARNER, event_id="wrong-event")
    check_receipt(db, one, move, foreign)
    saved = complete(db, move["attempt"], LEARNER, event_id=move["event"])
    due = datetime.fromisoformat(saved["due"])
    assert due == Clock.at + timedelta(minutes=10)
    patch.setattr(Clock, "at", due - timedelta(seconds=1))
    assert not scheduled(client)
    post(client, START, first, 400)
    post(client, START, first | {"item_id": str(saved["item_id"])}, 400)
    patch.setattr(Clock, "at", due)
    (repeat,) = scheduled(client)
    assert repeat["item_id"] == str(saved["item_id"]) and repeat["key"] == first["key"]
    assert not scheduled(foreign)
    assert first["version"] == repeat["version"] == VERSION
    assert f'/evidence/{saved["evidence_id"]}"' not in get(foreign, "/evidence")
    post(
        foreign,
        f"/evidence/{saved['evidence_id']}/review",
        {"csrf": csrf, "decision": "accept"},
        404,
    )
    two = post(client, START, repeat)
    assert two != one
    post(client, START, repeat, 400)
    assert not scheduled(client)
    second = play(client, two)
    post(client, START, repeat, 400)
    assert not scheduled(client)
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    post(client, START, repeat, 400)
    earlier = check_receipt(db, one, move, foreign)
    later = check_receipt(db, two, second, foreign)
    assert f'href="{one}">Previous defense review</a>' in later
    assert "Previous defense review" not in earlier
    assert due.isoformat() in earlier and (due + timedelta(days=2)).isoformat() in later
    assert get(browser(db), GAMES) == games
    with pytest.raises(ValueError):
        complete(db, second["attempt"], LEARNER, event_id=move["event"])
    check_rows(db, evidence)
    review_evidence(db, evidence, decision="reject", actor="fixture")
    patch.setattr(Clock, "at", due + timedelta(days=2))
    assert not scheduled(client)
    post(client, START, repeat, 400)
    with pytest.raises(ValueError):
        complete(db, second["attempt"], LEARNER)


def check_receipt(db, url, move, foreign):
    page = get(browser(db), url)
    assert "Verified correct" in page and "Rb1" in page
    assert "Learning result: success; unassisted" in page
    receipt = complete(db, move["attempt"], LEARNER, event_id=move["event"])
    assert complete(db, move["attempt"], LEARNER) == receipt
    assert f"Next review: {receipt['due']}" in page
    link = f"/evidence/{receipt['evidence_id']}"
    assert f'href="{link}">Evidence</a>' in page
    get(browser(db), link)
    get(foreign, link, 404)
    get(foreign, url, 404)
    return page


def check_rows(db, evidence):
    for table in (
        "objective_requests",
        "objective_results",
        "unified_training_enrollments",
        "unified_training_completions",
        "training_attempts",
        "unified_sessions",
    ):
        assert count(db, table) == 2
    assert count(db, "training_items") == 1 and count(db, "evidence_mappings") == 3
    assert count(db, "evidence_review_events") == 0
    rows = db.connection.execute(
        """SELECT s.attempt_id,s.snapshot_hash,c.event_id,c.evidence_id,t.id AS review,
        t.reviewed_at,t.rating,i.source_ref,v.created_at,r.result_json
        FROM unified_sessions s JOIN unified_training_enrollments e USING(attempt_id)
        JOIN unified_training_completions c USING(attempt_id)
        JOIN unified_session_events v USING(attempt_id,event_id)
        JOIN objective_results r USING(attempt_id,event_id)
        JOIN training_items i ON i.id=e.item_id
        JOIN training_attempts t ON t.id=c.training_attempt_id AND t.item_id=i.id
        WHERE s.subject=? AND e.subject=? AND s.source_version=? AND s.source_key=?
        AND i.skill='fork' AND i.operation='prevent'""",
        (LEARNER, LEARNER, VERSION, str(evidence)),
    ).fetchall()
    assert len(rows) == 2 and rows[0]["snapshot_hash"] == rows[1]["snapshot_hash"]
    for key in ("attempt_id", "event_id", "review", "evidence_id", "reviewed_at"):
        assert rows[0][key] != rows[1][key]
    for row in rows:
        assert row["source_ref"] == source_ref(
            LEARNER, VERSION, str(evidence), row["snapshot_hash"]
        )
        assert row["rating"] == "good" and row["reviewed_at"] == row["created_at"]
        assert json.loads(row["result_json"])["status"] == "correct"
        observation = db.connection.execute(
            "SELECT * FROM evidence_mappings WHERE id=? AND skill='fork' AND operation='prevent' "
            "AND source_provenance='training_attempt' AND human_validated=0",
            (row["evidence_id"],),
        ).fetchone()
        assert training_context(db, observation)[0]["attempt_id"] == row["attempt_id"]


def controls(db, evidence, patch):
    client = browser(db)
    rehearsal, offer = forms(get(client, LIBRARY), START)
    assert "training" not in rehearsal
    play(client, post(client, START, rehearsal))
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    assert count(db, "training_items") == count(db, "unified_training_enrollments") == 0
    url = post(client, START, offer)
    card = tuple(db.connection.execute("SELECT * FROM training_items").fetchone())
    play(client, url, "h2h3")
    assert process(db, LEARNER)["outcomes"] == {"unresolved": 1}
    assert "Ungraded" in get(client, url)
    with pytest.raises(ValueError):
        complete(db, url.split("/")[-1], LEARNER)
    (retry,) = scheduled(client)
    hinted = post(client, START, retry)
    (hint,) = forms(get(client, hinted), "/unified/hint")
    post(client, "/unified/hint", hint)
    play(client, hinted)
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    page = get(client, hinted)
    assert "A hint was used" in page and "Retry without assistance" in page
    (retry,) = forms(page, START)
    assert retry["item_id"] == scheduled(client)[0]["item_id"]
    receipt = complete(db, hinted.split("/")[-1], LEARNER)
    assert (
        receipt["assistance"] == "assisted" and receipt["rating"] is receipt["evidence_id"] is None
    )
    url = post(client, START, retry)
    move = play(client, url)

    review = unified_capture_completion.review_item_in_transaction

    def fail(*args, **kw):
        review(*args, **kw)
        raise RuntimeError("synthetic rollback after FSRS writes")

    with patch.context() as fault:
        fault.setattr(unified_capture_completion, "review_item_in_transaction", fail)
        assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    assert process(db, LEARNER)["processed"] == 0
    assert tuple(db.connection.execute("SELECT * FROM training_items").fetchone()) == card
    assert count(db, "training_attempts") == 0 and count(db, "evidence_mappings") == 1
    assert count(db, "unified_training_completions") == 1
    assert not scheduled(client)
    post(client, START, retry, 400)
    action = "/unified/complete-learning"
    (update,) = forms(get(client, url), action)
    assert post(client, action, update) == url
    assert post(client, action, update) == url
    assert complete(db, move["attempt"], LEARNER)["rating"] == "good"
    assert count(db, "training_attempts") == 1 and count(db, "evidence_mappings") == 2
    assert count(db, "unified_training_completions") == 2


def stale(db, evidence, patch):
    client = browser(db)
    (offer,) = scheduled(client, LIBRARY)
    review_evidence(db, evidence, decision="accept", actor="fixture")
    post(client, START, offer, 400)
    assert count(db, "training_items") == 0
    (fresh,) = scheduled(client, LIBRARY)
    assert fresh["snapshot"] != offer["snapshot"]
    move = play(client, post(client, START, fresh))
    review_evidence(db, evidence, decision="reject", actor="fixture")
    assert process(db, LEARNER)["outcomes"] == {"unresolved": 1}
    result = db.connection.execute("SELECT result_json FROM objective_results").fetchone()
    assert json.loads(result[0])["reason"] == "source_unavailable"
    with pytest.raises(ValueError):
        complete(db, move["attempt"], LEARNER)
    assert not scheduled(client)
    assert count(db, "training_attempts") == count(db, "unified_training_completions") == 0
    assert count(db, "evidence_mappings") == 1
