"""Verify the first receipt and the exact due boundary under a different goal."""

import json
import re
from contextlib import closing
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from chess_coach import practice_server, unified_capture_completion
from chess_coach.db import Database
from chess_coach.objective_fork_contract import MISS_VERSION
from chess_coach.objective_worker import process
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import (
    BASE,
    HEADERS,
    MOVE,
    START,
    Clock,
    count,
    forms,
    get,
    play,
    post,
)
from tests.fork_execution_support import FINISH, LIBRARY, T, _forms, _launch, _scheduled, _state
from tests.fork_import_games import SUBJECT

MATE = "/plan?minutes=10&goal=mate"
REVIEW = "Start scheduled fork review"


def choice(page, label, *, first=False):
    # Pick the visible button before reading any of its form fields.
    starts = re.findall(f'<form method="post" action="{START}">.*?</form>', page, re.S)
    (selected,) = [form for form in starts if f"<button>{label}</button>" in form]
    if first:
        assert starts[0] == selected
    (fields,) = forms(selected, START)
    return fields


def answer(db, client, url):
    Clock.at += timedelta(seconds=1)
    ordinary = get(client, url)
    assert 'href="/coaching">Back to coaching' in ordinary and "Synthetic practice" not in ordinary
    attempt = play(client, url, "b5c7")["attempt"]
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    return attempt


def review(db, client, attempt, key):
    receipt = complete(db, attempt, SUBJECT)
    due = datetime.fromisoformat(receipt["due"])
    assert receipt["rating"] == "good" and due == T.replace(microsecond=0, minute=10, second=1)
    before = _state(db)
    assert [len(rows) for rows in before] == [1, 1, 1, 1, 3, 1, 1]
    assert not _forms(client, LIBRARY)
    with pytest.raises(ValueError, match="another import"):
        _launch(db, "copy", key=str(key))
    assert count(db, "unified_sessions") == 1
    scheduled = _due(db, client, due, receipt, before)
    assert complete(db, attempt, SUBJECT) == receipt
    item = receipt["item_id"]
    enrolled = {(attempt, "1", item), (scheduled, "1", item)}
    assert len(enrolled) == 2 and _sessions(db) == enrolled
    rehearsal = _rehearse(db, client, key)
    assert count(db, "unified_sessions") == 3
    assert _sessions(db) == enrolled | {(rehearsal, str(key), None)}
    return scheduled


def _sessions(db):
    rows = db.connection.execute(
        """SELECT s.attempt_id, s.source_key, e.item_id FROM unified_sessions s
        LEFT JOIN unified_training_enrollments e USING (attempt_id)"""
    )
    return {tuple(row) for row in rows}


def _due(db, client, due, receipt, before):
    # Both views must follow the original card, right down to the
    # microsecond. Submit both forms to check the shared review attempt.
    Clock.at = due - timedelta(microseconds=1)
    response = client.get("/library", base_url=BASE, headers=HEADERS)
    assert response.status_code == 200 and "X-Chess-Release" not in response.headers
    overview = response.text
    assert 'href="/recognition"' in overview and 'href="/library?family=capture"' in overview
    assert 'href="/unified/defenses/resume"' in overview
    assert 'href="/coaching">Practice your recurring patterns' in get(client, MATE)
    early = get(client, LIBRARY)
    assert not _forms(client, MATE) and not _scheduled(early)
    assert REVIEW not in early
    Clock.at = due
    (daily,) = _forms(client, MATE)
    page = get(client, LIBRARY)
    library = choice(page, REVIEW, first=True)
    assert _scheduled(page) == [library] and library["training"] == "1"
    practice = choice(page, "Practice this fork (no schedule change)")
    assert practice["key"] == library["key"] and "training" not in practice
    assert daily["item_id"] == str(receipt["item_id"])
    assert daily["key"] == library["key"] == "1"
    assert before == _state(db)
    url = post(client, START, daily)
    assert post(client, START, library) == url
    assert count(db, "unified_sessions") == count(db, "unified_training_enrollments") == 2
    started = _sessions(db)
    attempt = answer(db, client, url)
    assert _sessions(db) == started
    assert count(db, "training_items") == 1 and count(db, "training_attempts") == 2
    return attempt


def _rehearse(db, client, key):
    # The copy can still be played without a grade or an enrollment.
    before = _state(db)[:4]
    form = choice(get(client, LIBRARY), "Practice this copy (no schedule change)")
    assert form["key"] == str(key) and "training" not in form
    attempt = play(client, post(client, START, form), "b5c7")["attempt"]
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    assert _state(db)[:4] == before
    assert [len(rows) for rows in _state(db)] == [1, 2, 2, 2, 4, 3, 3]
    return attempt


# Use the same proxy contract as the deployed app, including its backend Host.
BACKEND = "https://localhost"
ORIGIN = BASE + ":9443"
PROXY = {**HEADERS, "Origin": ORIGIN}
QUEUED = "This legal move needs verification."


def _destination(link):
    target = urlsplit(link)
    assert link.startswith("/") and not (target.scheme or target.netloc or target.fragment)
    if target.path == "/library":
        assert link in {"/library", LIBRARY}
    elif target.path == "/plan":
        query = parse_qs(target.query, keep_blank_values=True)
        assert query.keys() <= {"goal", "cursor", "renew", "limit", "opening_token"}
        assert query.get("goal", ["fork"]) == ["fork"]
    elif target.path.startswith("/unified/"):
        assert re.fullmatch(r"/unified/[\w-]{32}", target.path)
        assert not target.query or re.fullmatch(r"step=\d+", target.query)
    else:
        assert re.fullmatch(r"/evidence/\d+", link)


def _action(method, action, pairs):
    fields = dict(pairs)
    assert len(fields) == len(pairs)
    if method == "get":
        assert action == "/plan"
        assert {"goal", "minutes"} <= fields.keys() <= {"goal", "minutes", "limit", "opening_token"}
        return
    assert method == "post" and fields["csrf"]
    if action == START:
        assert fields["source_type"] == "own-game" and fields["version"] == MISS_VERSION
        assert fields["training"] == "1" and fields["key"].isdigit()
        assert re.fullmatch(r"[0-9a-f]{64}\.[0-9a-f]{64}", fields["snapshot"])
        assert fields.keys() <= {
            "csrf",
            "source_type",
            "version",
            "key",
            "snapshot",
            "training",
            "cursor",
            "puzzle_id",
            "window_offer",
            "item_id",
            "opening_token",
            "opening_window_cursor",
            "prerequisite_token",
        }
        return
    assert action in {MOVE, "/unified/hint", "/unified/reveal", FINISH}
    assert fields["attempt"]
    if action == FINISH and "check_queue" in fields:
        assert fields.keys() == {"attempt", "csrf", "check_queue"} and fields["check_queue"] == "1"
    elif action == FINISH:
        assert fields.keys() == {"attempt", "csrf"}
    else:
        names = {"attempt", "csrf", "event"}
        assert fields["event"]
        assert fields.keys() == (names | {"move", "promotion"} if action == MOVE else names)


def _page(visit, path):
    from tests.test_web import _PlanForms

    client, backend, headers = visit
    read = {k: v for k, v in headers.items() if k != "Origin"}
    response = client.get(path, base_url=backend, headers=read)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    expected = ["a" * 40] if path == "/library" else []
    assert response.headers.getlist("X-Chess-Release") == expected
    assert "Synthetic practice" in response.text
    assert f'href="{LIBRARY}">Scheduled forks</a>' in response.text
    assert "Back to coaching" not in response.text
    parsed = _PlanForms(response.text)
    assert not parsed.overrides
    assert {"/plan", "/library", LIBRARY} <= set(parsed.links)
    for link in parsed.links:
        _destination(link)
    for method, action, pairs in parsed.controls:
        _action(method, action, pairs)
    if path.startswith("/evidence/"):
        assert not parsed.controls and 'name="decision"' not in response.text
        for label in ("Accept", "Reject", "Revoke"):
            assert f">{label}</button>" not in response.text
    return response.text


def _send(visit, path, fields, status=303):
    client, backend, headers = visit
    response = client.post(path, data=fields, base_url=backend, headers=headers)
    assert response.status_code == status and response.headers["Cache-Control"] == "no-store"
    assert "X-Chess-Release" not in response.headers
    return response.location


def _first_start(client):
    _page(client, "/plan")
    _page(client, "/library")
    (daily,) = _scheduled(_page(client, "/plan?minutes=10&goal=fork"))
    assert daily["cursor"] and daily["window_offer"]
    key = daily["key"]
    library = _scheduled(_page(client, LIBRARY))
    (offer,) = [form for form in library if form["key"] == key]
    assert daily["snapshot"] == offer["snapshot"]
    one = _send(client, START, daily)
    assert _send(client, START, offer) == one
    assert one in _page(client, LIBRARY)
    return one, key


def isolated_due(app, path, patch, backend=BACKEND, headers=PROXY):
    client = app.test_client(), backend, headers
    one, key = _first_start(client)
    with closing(Database(path, read_only=True)) as db:
        assert count(db, "unified_sessions") == count(db, "unified_training_enrollments") == 1
        first = _miss(client, db, one, key, patch)
        two = _return(client, db, first, key, patch)
        assert two != one
        _receipts(client, db, one, two, first, key)
    name = app.config["SESSION_COOKIE_NAME"]
    cookie = client[0].get_cookie(name, domain=urlsplit(backend).hostname)
    assert (
        cookie.secure and cookie.http_only and cookie.same_site == "Strict" and cookie.origin_only
    )
    return one, two, name, cookie.value


def fresh_exercise(app, path, prior, backend=BACKEND, headers=PROXY):
    client = app.test_client(), backend, headers
    overview = _page(client, "/library")
    assert all(url not in overview for url in prior)
    with closing(Database(path, read_only=True)) as db:
        assert [len(rows) for rows in _state(db)] == [0, 0, 0, 0, 2, 0, 0]
        assert count(db, "unified_sessions") == 0
        one, _ = _first_start(client)
        assert one not in prior and forms(_page(client, one), MOVE)
        assert count(db, "unified_sessions") == 1
        assert [len(rows) for rows in _state(db)] == [1, 0, 1, 0, 2, 0, 0]


def _miss(client, db, url, key, patch):
    def interrupt(*args, **kwargs):
        raise RuntimeError("interrupt after verification")

    (illegal,) = forms(_page(client, url), MOVE)
    assert _send(client, MOVE, illegal | {"move": "a1a8"}) == url
    page = _page(client, url)
    assert "That move is not legal. Try again." in page and QUEUED not in page
    assert count(db, "objective_requests") == count(db, "training_attempts") == 0
    (fields,) = forms(page, MOVE)
    assert fields["attempt"] == illegal["attempt"] and fields["event"] != illegal["event"]
    assert forms(page, "/unified/hint") and forms(page, "/unified/reveal")
    Clock.at += timedelta(seconds=1)
    with patch.context() as fault:
        fault.setattr(unified_capture_completion, "review_item_in_transaction", interrupt)
        move = "e2d3" if key == "2" else "e7d6"
        assert _send(client, MOVE, fields | {"move": move}) == url
    return _retry(client, db, url, fields["attempt"])


def _retry(client, db, url, attempt):
    assert count(db, "objective_requests") == count(db, "objective_results") == 1
    assert count(db, "training_attempts") == count(db, "unified_training_completions") == 0
    assert "Finish learning" in _page(client, LIBRARY)
    page = _page(client, url)
    assert QUEUED not in page and "Verified incorrect" in page
    (retry,) = forms(page, FINISH)
    assert "check_queue" not in retry
    assert _send(client, FINISH, retry) == _send(client, FINISH, retry) == url
    assert [len(rows) for rows in _state(db)] == [1, 1, 1, 1, 3, 1, 1]
    receipt = _stored(db, attempt)
    assert receipt["rating"] == "again"
    return receipt


def _return(client, db, first, key, patch):
    due = datetime.fromisoformat(first["due"])
    Clock.at = due - timedelta(microseconds=1)
    assert not any(f["key"] == key for f in _scheduled(_page(client, MATE)))
    assert REVIEW not in _page(client, LIBRARY)
    Clock.at = due
    (daily,) = [f for f in _scheduled(_page(client, MATE)) if f["key"] == key]
    library = choice(_page(client, LIBRARY), REVIEW, first=True)
    assert daily["item_id"] == str(first["item_id"])
    assert daily["key"] == library["key"] == key
    assert daily["snapshot"] == library["snapshot"]
    url = _send(client, START, daily)
    assert _send(client, START, library) == url
    return _answer_due(client, db, url, key, patch)


def _answer_due(client, db, url, key, patch):
    (fields,) = forms(_page(client, url), MOVE)
    Clock.at += timedelta(seconds=1)
    move = "b4c2" if key == "2" else "b5c7"
    # The first attempt has a verified result. It cannot clear this event's notice.
    submitted = fields | {"move": move}
    lookup = practice_server.verification_status
    checked = []

    def observe(store, owner, attempt, event):
        checked.append((owner, attempt, event))
        return lookup(store, owner, attempt, event)

    turns = []

    def defer(store, owner, *, limit):
        turns.append((owner, limit))

    with patch.context() as delay:
        delay.setattr(practice_server, "process", defer)
        delay.setattr(practice_server, "verification_status", observe)
        assert _send(client, MOVE, submitted) == url
        assert checked == [(SUBJECT, fields["attempt"], fields["event"])]
        assert count(db, "objective_requests") == 2 and count(db, "objective_results") == 1
        version = _version(db)
        events = _events(db)
        _check_delay(client, db, url, version, turns, move)
    # A turn that left this request queued must leave a usable control.
    check = _queued_form(client, url)
    assert _version(db) == version
    assert _send(client, FINISH, check) == url
    page = _page(client, url)
    assert QUEUED not in page and "Verified correct" in page
    assert not forms(page, FINISH)
    assert count(db, "training_attempts") == 2
    version = _version(db)
    _send(client, FINISH, check, 409)
    assert _version(db) == version
    assert _events(db) == events
    return url


def _check_delay(client, db, url, version, turns, move):
    assert QUEUED in _page(client, url)
    assert f'href="{url}">Check queued verification</a>' in _page(client, LIBRARY)
    check = _queued_form(client, url)
    assert _version(db) == version
    browser, backend, headers = client
    for change in ({"Origin": backend + "/"}, {"Host": "other.invalid"}):
        _send((browser, backend, headers | change), FINISH, check, 403)
    _send(client, FINISH, check | {"csrf": "wrong"}, 403)
    _send(client, FINISH, check | {"attempt": "other"}, 409)
    _send(client, FINISH, {k: v for k, v in check.items() if k != "attempt"}, 409)
    _send(client, FINISH, check | {"move": move}, 400)
    assert turns == [(SUBJECT, 1)]
    assert _send(client, FINISH, check) == url
    assert turns == [(SUBJECT, 1)] * 2


def _events(db):
    return db.connection.execute("SELECT * FROM unified_session_events ORDER BY rowid").fetchall()


def _version(db):
    # A commit on any request connection changes the observer's data version.
    return db.connection.execute("PRAGMA data_version").fetchone()[0]


def _queued_form(client, url):
    page = _page(client, url)
    assert "Refresh this page" not in page and "refresh this attempt" not in page
    assert not forms(page, MOVE)
    assert '<button type="submit">Check queued verification</button>' in page
    (check,) = forms(page, FINISH)
    assert check["check_queue"] == "1" and check["attempt"] == url.split("/")[-1]
    return check


def _stored(db, attempt):
    row = db.connection.execute(
        "SELECT response_json FROM unified_training_completions WHERE attempt_id=?", (attempt,)
    ).fetchone()
    return json.loads(row[0])


def _receipts(client, db, one, two, first, key):
    version = _version(db)
    before = _state(db)
    assert [len(rows) for rows in before] == [1, 2, 2, 2, 4, 2, 2]
    second = _stored(db, two.split("/")[-1])
    assert second["rating"] == "good" and second["item_id"] == first["item_id"]
    assert len({int(key), first["evidence_id"], second["evidence_id"]}) == 3
    links = _page(client, "/library")
    for url, receipt in ((one, first), (two, second)):
        assert _open_receipt(client, links, url, receipt) == f"/evidence/{key}"
    browser, backend, _ = client
    with browser.session_transaction(base_url=backend) as session:
        accept = {"csrf": session["csrf"], "decision": "accept"}
    for evidence in (first["evidence_id"], second["evidence_id"], key):
        _send(client, f"/evidence/{evidence}/review", accept, 403)
    assert _version(db) == version
    assert _state(db) == before


def _open_receipt(client, links, url, receipt):
    assert f'href="{url}"' in links
    page = _page(client, url)
    assert f"Next review: {receipt['due']}" in page
    evidence = f"/evidence/{receipt['evidence_id']}"
    assert f'href="{evidence}"' in page
    detail = _page(client, evidence)
    assert f"<h2>Evidence {receipt['evidence_id']}</h2>" in detail
    assert "Source facts" in detail
    (source,) = re.findall(r'href="(/evidence/\d+)">View source evidence', page)
    assert f"<h2>Evidence {source.split('/')[-1]}</h2>" in _page(client, source)
    _page(client, LIBRARY)
    return source
