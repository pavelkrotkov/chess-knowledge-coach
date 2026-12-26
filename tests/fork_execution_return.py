"""Follow rendered Daily links through rollback and an exactly due return."""

from datetime import datetime, timedelta

from chess_coach.objective_worker import process
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import MOVE, START, Clock, browser, forms, get, post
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
