"""Keep the first scheduled decision through a second, independent import route."""

import os
from contextlib import closing, contextmanager
from datetime import timedelta
from types import SimpleNamespace

import pytest

from chess_coach import ops_worker, practice_boundary, practice_server, practice_store, web_release
from chess_coach.db import Database
from tests.capture_certificate_fixture import project
from tests.fork_defense_schedule import BASE, HEADERS, START, Clock, browser, count, get, play, post
from tests.fork_execution_return import check_evidence
from tests.fork_execution_support import (
    LIBRARY,
    T,
    _forms,
    _integrity,
    _interrupt,
    _launch,
    _scheduled,
    _state,
)
from tests.fork_import_due import ORIGIN, answer, choice, isolated_due, review
from tests.fork_import_games import OTHER, SITE, SUBJECT, Game, add

LOCAL = Game(1)
SYNC = Game(1, sync=True)
PLAYER = Game(1, SITE + "abcd/white", override=True)


@contextmanager
def first_import(path, patch, game):
    with closing(Database(path)) as seed:
        seed.initialize()
        assert add(seed, patch, game) == 1
        yield seed


def journeys(tmp_path, patch):
    Clock.at = T.replace(microsecond=0)
    # Only the first import is common. The next evidence key depends on
    # whether the player has already earned a grade in this database.
    with (
        first_import(tmp_path / "seed-local.sqlite", patch, LOCAL) as local,
        first_import(tmp_path / "seed-sync.sqlite", patch, SYNC) as sync,
        first_import(tmp_path / "seed-player.sqlite", patch, PLAYER) as player,
    ):
        _journeys(tmp_path, patch, {LOCAL: local, SYNC: sync, PLAYER: player})
        with patch.context() as private:
            _isolated(tmp_path, private, local)


def _journeys(tmp_path, patch, seeds):
    # Replay three points in time in each order. An ordinary reimport
    # can arrive after grading, before both offers, or while the worker
    # still owns a queued answer from the player-specific link.
    for name, first, second, case in (
        ("local", LOCAL, SYNC, _after),
        ("sync", SYNC, LOCAL, _after),
        ("offers", LOCAL, SYNC, _offers),
        ("stale", SYNC, LOCAL, _offers),
        ("pending", PLAYER, SYNC, _pending),
        ("reverse-link", SYNC, PLAYER, _pending),
    ):
        Clock.at = T.replace(microsecond=0)
        with closing(Database(tmp_path / f"imports-{name}.sqlite")) as db:
            seeds[first].connection.backup(db.connection)
            client = browser(db, SUBJECT)
            case(db, client, patch, second)
            # Identical text still has two source records. The player
            # links deliberately differ from the base URL stored by sync.
            records = db.connection.execute("SELECT count(*),count(DISTINCT pgn) FROM games")
            assert tuple(records.fetchone()) == (2, 2 if PLAYER in (first, second) else 1)
            _integrity(db)


def _after(db, client, patch, second):
    page = get(client, LIBRARY)
    offer = choice(page, "Practice and schedule this fork")
    assert _scheduled(page) == [offer] and offer["training"] == "1"
    attempt = answer(db, client, post(client, START, offer))
    key = add(db, patch, second)
    assert key == 3
    review(db, client, attempt, key)


def _offers(db, client, patch, second):
    assert add(db, patch, second) == 2
    # Both clients hold genuine signed offers issued before enrollment.
    # The second client can still resume the original key.
    other = browser(db, SUBJECT)
    offers = {form["key"]: form for form in _forms(other, LIBRARY)}
    assert offers.keys() == {"1", "2"}
    first = {f["key"]: f for f in _forms(client, LIBRARY)}["1"]
    url = post(client, START, first)
    assert post(other, START, offers["1"]) == url
    _compete(db, other, offers, second)
    attempt = answer(db, client, url)
    before = _state(db)
    for form in offers.values():
        post(other, START, form, 400)
    assert before == _state(db)
    review(db, other, attempt, 2)


def _compete(db, other, offers, second):
    # In the reverse order key 2 is first submitted only after grading.
    if second.sync:
        post(other, START, offers["2"], 400)
        assert count(db, "training_items") == count(db, "unified_sessions") == 1
        assert count(db, "unified_training_enrollments") == 1


def _pending(db, client, patch, second):
    (offer,) = _forms(client, LIBRARY)
    url = post(client, START, offer)
    Clock.at += timedelta(seconds=1)
    attempt = play(client, url, "b5c7")["attempt"]
    assert add(db, patch, second) == 2
    Clock.at += timedelta(seconds=1)
    # Interrupt the grade after the real scheduler write. The original
    # attempt must remain recoverable through the same link after rollback.
    for action in ("wait", "recover"):
        assert not _forms(client, LIBRARY) and url in get(client, LIBRARY)
        assert _launch(db, "again")["scheduled_action"] == action
        with pytest.raises(ValueError, match="another import"):
            _launch(db, "copy", key="2")
        assert count(db, "unified_sessions") == count(db, "training_items") == 1
        if action == "wait":
            _interrupt(db, patch, "correct")
    scheduled = review(db, client, attempt, 2)
    check_evidence(db, client, url, f"/unified/{scheduled}", offer["key"])


@contextmanager
def private_project(tmp_path, patch):
    # Stand in for installation and the bound listener only. Run the actual
    # release marker, path, lock and admission checks on invented inputs.
    root, control = project(tmp_path.resolve(), "operator")
    choice = practice_boundary.Selection(str(root), "a" * 40, "fixture-login", ORIGIN)
    project(choice.runtime, "synthetic")
    choice.root.chmod(0o700)
    choice.lock.touch(mode=0o600)
    releases = choice.runtime / "releases"
    releases.mkdir(mode=0o700)
    directory = releases / choice.commit
    directory.mkdir(mode=0o700)
    marker = directory / "COMMIT"
    marker.write_text(choice.commit)
    marker.chmod(0o400)
    env = SimpleNamespace(prefix=str(directory / "venv"))
    patch.setattr(ops_worker, "sys", env)
    patch.setattr(web_release, "sys", env)
    patch.setattr(web_release, "__file__", env.prefix + "/web_release.py")
    patch.setattr(practice_store, "_bound", lambda path: (1, 1))
    for key in list(os.environ):
        if key.startswith("CHESS_"):
            patch.delenv(key)
    directory.chmod(0o500)
    try:
        yield choice, control
    finally:
        directory.chmod(0o700)


def qualification(choice):
    with choice.lock.open("rb") as lock:
        ids = practice_boundary.layout(choice, lock.fileno())
        return practice_boundary.seal(choice, ids)


def _isolated(tmp_path, patch, seed):
    Clock.at = T.replace(microsecond=0)
    with private_project(tmp_path, patch) as (choice, control):
        _prepare(choice, control, seed, patch)
        original = control.read_bytes()
        expected = qualification(choice)
        _session_boundary(choice, expected)
        _drift(choice, expected)
        with practice_server.application(choice, expected) as app:
            isolated_due(app, choice.database, patch)
        assert control.read_bytes() == original
        assert not any((choice.runtime / "planning").iterdir())
        assert list(control.parent.iterdir()) == [control]


def _prepare(choice, control, seed, patch):
    with closing(Database(control)) as other, closing(Database(choice.database)) as db:
        seed.connection.backup(other.connection)
        seed.connection.backup(db.connection)
        # The second independent, mirrored miss qualifies the real Daily offer.
        game = Game(3, OTHER, True, "different", override=True)
        assert add(db, patch, game) == 2
        db.connection.execute(
            "INSERT INTO puzzle_corpora(version,source,checksum) VALUES(?,'fixture','hash')",
            (practice_boundary.CORPUS,),
        )
        db.connection.commit()
    choice.database.chmod(0o600)


def _drift(choice, expected):
    from tests.fork_import_due import BACKEND, PROXY

    path = choice.database
    original = path.read_bytes()
    with practice_server.application(choice, expected) as app:
        app.testing = True
        client = app.test_client()
        headers = PROXY | {"X-Chess-Release": "b" * 40}
        page = client.get("/library", base_url=BACKEND, headers=headers)
        assert page.status_code == 200 and page.headers["Cache-Control"] == "no-store"
        assert page.headers.getlist("X-Chess-Release") == [choice.commit]
        assert choice.project not in page.text and choice.login not in page.text
        assert choice.commit not in page.text
        head = client.head("/library", base_url=BACKEND, headers=headers)
        assert head.status_code == 200 and "X-Chess-Release" not in head.headers
        # Identical bytes on a new inode must not survive a request reopen.
        saved = path.rename(choice.runtime / "detached")
        path.write_bytes(original)
        path.chmod(0o600)
        with pytest.raises(ValueError):
            client.get("/plan", base_url=BACKEND, headers=PROXY)
        assert path.read_bytes() == saved.read_bytes() == original
        path.unlink()
        saved.rename(path)
        with pytest.raises(ValueError):
            client.get("/library", base_url=BACKEND, headers=PROXY)


def _session_boundary(choice, expected):
    from tests.fork_import_due import BACKEND, PROXY, _page, _send

    before = choice.database.read_bytes()
    with practice_server.application(choice, expected) as old:
        prior = old.test_client()
        (form,) = _scheduled(_page(prior, "/plan?minutes=10&goal=fork"))
        name = old.config["SESSION_COOKIE_NAME"]
        cookie = prior.get_cookie(name)
        assert cookie and name == "__Host-chess_coach_synthetic"
    with practice_server.application(choice, expected) as app:
        client = app.test_client()
        client.set_cookie(name, cookie.value)
        _send(client, START, form, 403)
        for denied in (
            client.get("/library", base_url=BACKEND),
            client.get("/library", base_url=BACKEND, headers={"Tailscale-User-Login": "other"}),
            client.get("/library", base_url=BASE, headers=PROXY),
            client.get("/plan", base_url=ORIGIN, headers=PROXY),
        ):
            assert denied.status_code == 403 and denied.headers["Cache-Control"] == "no-store"
            assert "X-Chess-Release" not in denied.headers and choice.commit not in denied.text
        _denials(client)
        # Change only the invented installation marker after valid admission.
        marker = choice.runtime / "releases" / choice.commit / "COMMIT"
        try:
            marker.chmod(0o600)
            marker.write_text("b" * 40)
            marker.chmod(0o400)
            refused = client.get("/library", base_url=BACKEND, headers=PROXY)
            assert refused.status_code == 500 and refused.headers["Cache-Control"] == "no-store"
            assert "X-Chess-Release" not in refused.headers and choice.commit not in refused.text
        finally:
            marker.chmod(0o600)
            marker.write_text(choice.commit)
            marker.chmod(0o400)
    assert choice.database.read_bytes() == before


def _denials(client):
    from tests.fork_import_due import BACKEND, PROXY, _page, _send

    (form,) = _scheduled(_page(client, "/plan?minutes=10&goal=fork"))
    for headers in (
        HEADERS,
        PROXY | {"Origin": BASE},
        PROXY | {"Origin": BASE + ":8449"},
        PROXY | {"Origin": ORIGIN + "/"},
        PROXY | {"Origin": "https://other.invalid:8448"},
        PROXY | {"Tailscale-User-Login": "another"},
    ):
        response = client.post(START, base_url=BACKEND, data=form, headers=headers)
        assert response.status_code == 403 and response.headers["Cache-Control"] == "no-store"
    _send(client, START, form | {"csrf": "wrong"}, 403)
    _send(client, "/evidence/1/review", form | {"decision": "accept"}, 403)
    _send(client, START, form | {"version": "other"}, 403)
    _send(client, START, form | {"source_type": "public"}, 403)
    _send(client, START, form | {"training": "0"}, 403)
    _send(client, START, form | {"snapshot": "invalid"}, 400)
    _send(client, "/practice/start", form, 403)
    _send(client, "/evidence/1/review", form | {"decision": "reject"}, 403)
    for path in (
        "/",
        "/evidence",
        "/coaching",
        "/recognition",
        "/unified/defenses/resume",
        "/plan/promotion",
        "/library?family=capture",
        "/library?family=fork&family=pawn",
        "/library?pawn_before=1",
    ):
        denied = client.get(path, base_url=BACKEND, headers=PROXY)
        assert "X-Chess-Release" not in denied.headers
        assert denied.status_code == 403 and denied.headers["Cache-Control"] == "no-store"
