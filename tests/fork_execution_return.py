"""Follow rendered Daily links through rollback and an exactly due return."""

from datetime import datetime, timedelta

from chess_coach.objective_worker import process
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import BASE, MOVE, START, Clock, browser, forms, get, post
from tests.fork_execution_games import _displace, _signed
from tests.fork_execution_support import (
    FINISH,
    LIBRARY,
    PLAN,
    _interrupt,
    _link,
    _scheduled,
    _state,
)
from tests.objective_fork_support import SUBJECT


def _follow(db, client, url, label):
    # Browser requests use other connections. A committed write from any of
    # these GETs would change the observer connection's data version.
    before = db.connection.execute("PRAGMA data_version").fetchone()[0]
    daily = _link(get(client, LIBRARY), "Daily plan")
    page = get(client, daily)
    href = _link(page, label)
    assert href == url
    assert not _scheduled(page)
    assert _link(get(client, PLAN), label) == url
    result = get(client, href)
    for name in (SUBJECT.upper(), "another"):
        foreign = browser(db, name)
        assert url not in get(foreign, daily)
        get(foreign, url, 404)
    assert db.connection.execute("PRAGMA data_version").fetchone()[0] == before
    return result


def displaced(db, patch):
    client = browser(db, SUBJECT)
    url = _signed(db, client)
    _displace(db, url.split("/")[-1])
    # The ten-source preview can no longer link this attempt directly.
    # Exercise the persistent path back to Daily from the rendered page.
    assert url not in get(client, LIBRARY)
    page = _follow(db, client, url, "Resume scheduled fork")
    (answer,) = forms(page, MOVE)
    assert post(client, MOVE, answer | {"move": "b5d6"}) == url
    queued = _follow(db, client, url, "Check queued verification")
    assert "Verification is queued" in queued and not forms(queued, FINISH)
    _finish(db, patch, client, url)


def _finish(db, patch, client, url):
    # The verified move survives the failed review and a repeated finish
    # must produce exactly one linked receipt.
    _interrupt(db, patch, "correct")
    verified = _follow(db, client, url, "Finish learning")
    (update,) = forms(verified, FINISH)
    assert update["attempt"] == url.split("/")[-1]
    assert post(client, FINISH, update) == post(client, FINISH, update) == url
    assert "Learning result: success" in get(client, url)
    assert url not in get(client, PLAN)
    assert [len(rows) for rows in _state(db)] == [1, 1, 1, 1, 15, 1, 1]


def _play(db, client, url, move, verdict):
    # Leave the attempt page and follow navigation as a returning learner.
    daily = _link(get(client, url), "Daily plan")
    link = _link(get(client, daily), "Resume scheduled fork")
    assert link == url
    (answer,) = forms(get(client, link), MOVE)
    assert answer["attempt"] == url.split("/")[-1]
    assert post(client, MOVE, answer | {"move": move}) == url
    assert process(db, SUBJECT)["outcomes"] == {verdict: 1}
    assert process(db, SUBJECT)["processed"] == 0
    page = get(client, url)
    assert "Learning result" in page and not forms(page, FINISH)
    return complete(db, answer["attempt"], SUBJECT)


def due_return(db):
    client = browser(db, SUBJECT)
    (form,) = _scheduled(get(client, LIBRARY))
    one = post(client, START, form)
    first = _play(db, client, one, "e7d6", "incorrect")
    assert first["rating"] == "again"
    _due_replay(db, client, one, first, form)


def _due_replay(db, client, one, first, form):
    # The same snapshot becomes playable at due, never one microsecond early.
    due = datetime.fromisoformat(first["due"])
    Clock.at = due - timedelta(microseconds=1)
    assert not _scheduled(get(client, PLAN))
    Clock.at = due
    (repeat,) = _scheduled(get(client, PLAN))
    assert repeat["item_id"] == str(first["item_id"]) and repeat["snapshot"] == form["snapshot"]
    post(client, START, {k: v for k, v in repeat.items() if k != "snapshot"}, 400)
    _second(db, client, one, first, repeat)


def _second(db, client, one, first, repeat):
    # Replaying the original miss must leave the new grade alone.
    two = post(client, START, repeat)
    assert two != one
    second = _play(db, client, two, "b5d6", "correct")
    assert second["rating"] == "good" and second["item_id"] == first["item_id"]
    assert complete(db, one.split("/")[-1], SUBJECT) == first
    assert [len(rows) for rows in _state(db)] == [1, 2, 2, 2, 3, 2, 2]
    check_evidence(db, client, one, two, repeat["key"])


def _receipt_link(db, client, url, source):
    page = get(client, url)
    assert _link(page, "View source evidence") == source
    (receipt,) = db.connection.execute(
        "SELECT evidence_id FROM unified_training_completions WHERE attempt_id=?",
        (url.split("/")[-1],),
    )
    link = f"/evidence/{receipt[0]}"
    assert f'href="{link}">Evidence</a>' in page
    return link


def _reviews(db):
    return db.connection.execute("SELECT * FROM evidence_review_events ORDER BY id").fetchall()


def _check_detail(client, foreign, csrf, link):
    detail = get(client, link)
    assert f"<h2>Evidence {link.split('/')[-1]}</h2>" in detail
    assert f"Subject: {SUBJECT}." in detail
    assert client.get(link, base_url=BASE).status_code == 403
    get(foreign, link, 404)

    action = link + "/review"
    (form,) = forms(detail, action)
    accept = form | {"decision": "accept"}
    anonymous = client.post(action, data=accept, base_url=BASE, headers={"Origin": BASE})
    assert anonymous.status_code == 403
    post(foreign, action, accept | {"csrf": "wrong"}, 403)
    post(foreign, action, accept | {"csrf": csrf}, 404)
    return link, action, accept


def check_evidence(db, client, one, two, key):
    before = _state(db)
    reviews = _reviews(db)
    source = f"/evidence/{key}"
    first = _receipt_link(db, client, one, source)
    second = _receipt_link(db, client, two, source)
    assert len({source, first, second}) == 3

    # Same database, proxy login and actor. Only the configured subject differs.
    foreign = browser(db, "another")
    listing = get(client, "/evidence")
    normalized = get(browser(db, SUBJECT.upper()), "/evidence")
    hidden = get(foreign, "/evidence")
    assert "No evidence on this page" in hidden
    with foreign.session_transaction(base_url=BASE) as session:
        csrf = session["csrf"]
    assert csrf
    assert client.get("/evidence", base_url=BASE).status_code == 403
    controls = []
    for link in (first, second, source):
        href = f'href="{link}"'
        assert href in listing and href in normalized and href not in hidden
        controls.append(_check_detail(client, foreign, csrf, link))
        assert _reviews(db) == reviews and _state(db) == before

    # Only after all denials, prove the same review is valid for the owner.
    for link, action, accept in controls:
        assert post(client, action, accept) == link
    events = _reviews(db)[len(reviews) :]
    assert [(row["evidence_id"], row["decision"], row["actor"]) for row in events] == [
        (int(link.split("/")[-1]), "accept", "fixture") for link in (first, second, source)
    ]
