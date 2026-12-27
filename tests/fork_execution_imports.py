"""Keep the first scheduled decision through a second, independent import route."""

import os
import socket
from contextlib import chdir, closing, contextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from chess_coach import (
    ops_worker,
    practice_boundary,
    practice_loopback,
    practice_server,
    practice_store,
    practice_transport,
    web_release,
)
from chess_coach.db import Database
from chess_coach.web_socket import browser_socket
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
from tests.fork_import_due import (
    BACKEND,
    ORIGIN,
    PROXY,
    answer,
    choice,
    fresh_exercise,
    isolated_due,
    review,
)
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
        for mode in ("proxy", "loopback-v1"):
            with patch.context() as private:
                _isolated(tmp_path / mode, private, local, mode)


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
    # Keep real Unix sockets even for pytest roots longer than sun_path.
    bind = practice_transport._bind

    def short_bind(listener, path):
        with chdir(path.parent):
            bind(listener, path.name)

    patch.setattr(practice_transport, "_bind", short_bind)
    root, control = project(tmp_path.resolve(), "operator")
    choice = practice_boundary.Selection(
        str(root), "a" * 40, "fixture-login", ORIGIN, "verification"
    )
    for phase in (choice, replace(choice, phase="exercise")):
        project(choice.runtime, phase.root.name)
        phase.root.chmod(0o700)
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
    for key in list(os.environ):
        if key.startswith(("CHESS_", "LICHESS_")):
            patch.delenv(key)
    directory.chmod(0o500)
    try:
        ordinary = choice.runtime / "web.sock"
        with browser_socket(ordinary) as held, socket.socket(socket.AF_UNIX) as sentinel:
            with chdir(choice.runtime):
                sentinel.bind(ordinary.name)
            pin = ordinary.lstat()
            yield choice, control
            assert os.path.samestat(ordinary.lstat(), pin)
            lock = choice.runtime / "web.sock.lock"
            assert os.path.samestat(lock.stat(), os.fstat(held))
            assert not choice.socket.exists()
    finally:
        directory.chmod(0o700)


def qualification(choice):
    import hashlib
    import json

    releases = choice.runtime / "releases"
    directory = releases / choice.commit
    runtime = choice.root / ".runtime"
    paths = (
        choice.runtime,
        releases,
        directory,
        directory / "COMMIT",
        choice.lock,
        choice.root,
        runtime,
        runtime / "data",
        runtime / "planning",
        choice.database,
    )
    ids = [(path.stat().st_dev, path.stat().st_ino) for path in paths]
    fields = [
        choice.project,
        choice.commit,
        choice.login,
        choice.origin,
        choice.phase,
        "fixture_learner",
        "fixture_reviewer",
        "synthetic-fork-42",
        ids,
        hashlib.sha256(choice.database.read_bytes()).hexdigest(),
    ]
    if choice.mode == "loopback-v1":
        fields.insert(0, "loopback-v1")
    return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()


def _isolated(tmp_path, patch, seed, mode):
    Clock.at = T.replace(microsecond=0)
    with private_project(tmp_path, patch) as (choice, control):
        exercise = replace(choice, phase="exercise")
        assert choice.socket == exercise.socket == choice.runtime / "practice.sock"
        assert choice.lock == exercise.lock == choice.runtime / "practice.sock.lock"
        with closing(Database(control)) as other:
            seed.connection.backup(other.connection)
        original = control.read_bytes()
        for phase in (choice, exercise):
            _prepare(phase, patch)
        assert not choice.database.samefile(exercise.database)
        if mode == "loopback-v1":
            _channel(choice, patch)
        else:
            _https(choice, exercise, patch)
        assert control.read_bytes() == original
        assert not any((choice.runtime / "planning").iterdir())
        assert list(control.parent.iterdir()) == [control]


def _https(choice, exercise, patch):
    expected = qualification(choice)
    fresh = qualification(exercise)
    assert expected != fresh
    _wrong_seal(exercise, expected, patch)
    _wrong_seal(replace(choice, origin=BASE + ":9444"), expected, patch)
    _session_boundary(choice, expected, patch)
    _drift(choice, expected)
    _transport_drift(choice, expected)
    with practice_server.application(choice, expected) as (app, _):
        one, two, name, cookie = isolated_due(app, choice.database, patch)
    receipts = choice.database.read_bytes()
    assert qualification(exercise) == fresh
    with pytest.raises(ValueError), practice_server.application(choice, qualification(choice)):
        pytest.fail("a used fixture passed cold admission")
    with practice_server.application(exercise, fresh) as (app, _):
        assert app.config["SESSION_COOKIE_NAME"] != name
        _reject_cookies(app, name, cookie, patch)
        fresh_exercise(app, exercise.database, (one, two))
    assert choice.database.read_bytes() == receipts


def _local(choice, expected, proof):
    return practice_loopback.application(
        choice.project, choice.commit, choice.origin, choice.phase, expected, proof
    )


def _channel(proxy, patch):
    choice = replace(
        proxy, mode="loopback-v1", login="fixture_operator", origin="http://127.0.0.1:49171"
    )
    exercise = replace(choice, phase="exercise", origin="http://127.0.0.1:49172")
    expected, fresh = qualification(choice), qualification(exercise)
    proof, other = "c" * 64, "d" * 64
    _cold_denials(proxy, choice, exercise, expected, proof, patch)
    headers = {"X-Practice-Channel": proof, "Origin": choice.origin}
    with _local(choice, expected, proof) as (app, listener):
        assert listener.family == socket.AF_UNIX and choice.socket.is_socket()
        _channel_denials(app, choice.origin, headers, other, exercise.origin, patch)
        _denials(app.test_client(), choice.origin, headers)
        one, two, name, cookie = isolated_due(app, choice.database, patch, choice.origin, headers)
        assert name == "__Host-chess_coach_loopback_verification"
    assert not choice.socket.exists() and qualification(exercise) == fresh
    stopped = app.test_client().get("/library", base_url=choice.origin, headers=headers)
    assert stopped.status_code == 403 and "X-Chess-Release" not in stopped.headers
    receipts = choice.database.read_bytes()
    with pytest.raises(ValueError), _local(choice, qualification(choice), other):
        pytest.fail("completed verification accepted as fresh")
    credentials = {"X-Practice-Channel": other, "Origin": exercise.origin}
    with _local(exercise, fresh, other) as (second, _):
        assert second.secret_key != app.secret_key
        assert second.config["SESSION_COOKIE_NAME"] != name
        _channel_denials(second, exercise.origin, credentials, proof, choice.origin, patch)
        _reject_cookies(second, name, cookie, patch, exercise.origin, credentials)
        fresh_exercise(second, exercise.database, (one, two), exercise.origin, credentials)
    assert choice.database.read_bytes() == receipts


def _cold_denials(proxy, choice, exercise, expected, proof, patch):
    with patch.context() as guard:
        guard.setattr("sqlite3.connect", lambda *a, **kw: pytest.fail("opened before admission"))
        for invalid in ("", proof.upper(), proof[:-1], proof + "0", "x" * 64):
            with pytest.raises(ValueError), _local(choice, expected, invalid):
                pytest.fail("invalid channel")
        for origin in (proxy.origin, choice.origin + "/", "http://localhost:49171"):
            wrong = replace(choice, origin=origin)
            with pytest.raises(ValueError), _local(wrong, qualification(wrong), proof):
                pytest.fail("invalid origin")
        for attempt in (
            practice_server.application(choice, expected),
            practice_server.application(replace(proxy, origin=choice.origin), expected),
            _local(choice, qualification(proxy), proof),
            _local(choice, qualification(replace(choice, mode="proxy")), proof),
            _local(exercise, expected, proof),
            _local(replace(choice, origin=exercise.origin), expected, proof),
        ):
            with pytest.raises(ValueError), attempt:
                pytest.fail("crossed practice boundary")


def _channel_denials(app, origin, headers, other, foreign, patch):
    from tests.fork_import_due import _page, _send

    client = app.test_client()
    plan = _page((client, origin, headers), "/plan?minutes=10&goal=fork")
    (form,) = _scheduled(plan)
    with patch.context() as guard:
        guard.setattr(practice_store.Store, "open", lambda _: pytest.fail("denial touched store"))
        for fields in (
            {"Origin": origin},
            headers | {"X-Practice-Channel": other},
            headers | {"X-Practice-Channel": headers["X-Practice-Channel"] + ",duplicate"},
            headers | HEADERS,
            headers | {"Forwarded": "for=unknown"},
            headers | {"X-Forwarded-User": "fixture"},
            headers | {"Authorization": "invalid"},
            headers | {"Host": foreign.removeprefix("http://")},
            headers | {"Host": "127.0.0.1"},
            headers | {"Origin": foreign},
        ):
            denied = client.get("/library", base_url=origin, headers=fields)
            assert denied.status_code == 403 and denied.headers["Cache-Control"] == "no-store"
            assert "X-Chess-Release" not in denied.headers and "Set-Cookie" not in denied.headers
            _send((client, origin, fields), START, form, 403)
        _send((client, origin, headers), START, form | {"csrf": "wrong"}, 403)


def _wrong_seal(choice, expected, patch):
    with patch.context() as guard:
        guard.setattr("sqlite3.connect", lambda *a, **kw: pytest.fail("opened with a wrong seal"))
        with pytest.raises(ValueError), practice_server.application(choice, expected):
            pytest.fail("wrong cold seal accepted")


def _prepare(choice, patch):
    with first_import(choice.database, patch, replace(LOCAL, override=True)) as db:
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
    path = choice.database
    original = path.read_bytes()
    with practice_server.application(choice, expected) as (app, _):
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


def _transport_drift(choice, expected):
    with practice_server.application(choice, expected) as (app, _):
        app.testing = True
        saved = choice.lock.rename(choice.runtime / "held")
        choice.lock.touch(mode=0o600)
        with pytest.raises(ValueError):
            app.test_client().get("/library", base_url=BACKEND, headers=PROXY)
        saved.replace(choice.lock)
    # A replacement before even the first request must survive shutdown.
    with pytest.raises(ValueError), practice_server.application(choice, expected) as (app, _):
        app.testing = True
        choice.socket.unlink()
        choice.socket.write_bytes(b"replacement")
        with pytest.raises(ValueError):
            app.test_client().get("/library", base_url=BACKEND, headers=PROXY)
    assert choice.socket.read_bytes() == b"replacement"
    choice.socket.unlink()


def _session_boundary(choice, expected, patch):
    from tests.fork_import_due import _page, _send

    before = choice.database.read_bytes()
    with practice_server.application(choice, expected) as (old, _):
        prior = old.test_client()
        (form,) = _scheduled(_page((prior, BACKEND, PROXY), "/plan?minutes=10&goal=fork"))
        name = old.config["SESSION_COOKIE_NAME"]
        cookie = prior.get_cookie(name)
        assert cookie and name == "__Host-chess_coach_synthetic_verification"
    with practice_server.application(choice, expected) as (app, _):
        client = app.test_client()
        _reject_cookies(app, name, cookie.value, patch)
        stale = app.test_client()
        stale.set_cookie(name, cookie.value)
        _send((stale, BACKEND, PROXY), START, form, 403)
        for denied in (
            client.get("/library", base_url=BACKEND),
            client.get(
                "/library", base_url=BACKEND, headers=PROXY | {"X-Practice-Channel": "a" * 64}
            ),
            client.get("/library", base_url=BACKEND, headers={"Tailscale-User-Login": "other"}),
            client.get("/library", base_url=BASE, headers=PROXY),
            client.get("/plan", base_url=ORIGIN, headers=PROXY),
            client.get("/library", base_url=BACKEND, headers=PROXY | {"Origin": BASE + ":8448"}),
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


def _reject_cookies(app, prior_name, prior_value, patch, backend=BACKEND, headers=PROXY):
    from urllib.parse import urlsplit

    from tests.fork_import_due import _page

    valid = app.test_client()
    _page((valid, backend, headers), "/library")
    name = app.config["SESSION_COOKIE_NAME"]
    value = valid.get_cookie(name, domain=urlsplit(backend).hostname).value
    current = f"{name}={value}"
    ordinary = "__Host-chess_coach_session=invented"
    prior = f"{prior_name}={prior_value}"
    # Preserve raw duplicates. Flask's cookie jar would merge them.
    raw = app.test_client(use_cookies=False)
    with patch.context() as guard:
        guard.setattr(practice_store.Store, "open", lambda _: pytest.fail("denial touched store"))
        for cookie in (
            ordinary,
            f"{ordinary}; {current}",
            f"{current}; {ordinary}",
            f"{current}; {current}",
            f"{current}; broken",
            f"{name}=",
            f"{name}=invalid",
            prior,
            f"{name}={prior_value}",
            f"{current}; {prior}",
        ):
            fields = headers | {"Cookie": cookie}
            response = raw.get("/library", base_url=backend, headers=fields)
            assert response.status_code == 403 and response.headers["Cache-Control"] == "no-store"
            assert "Set-Cookie" not in response.headers
            assert "X-Chess-Release" not in response.headers


def _denials(browser, backend=BACKEND, credentials=PROXY):
    from tests.fork_import_due import _page, _send

    client = browser, backend, credentials
    (form,) = _scheduled(_page(client, "/plan?minutes=10&goal=fork"))
    for headers in (
        {k: v for k, v in credentials.items() if k != "Origin"},
        credentials | {"Host": "other.invalid"},
        credentials | {"Origin": BASE},
        credentials | {"Origin": BASE + ":8448"},
        credentials | {"Origin": BASE + ":9444"},
        credentials | {"Origin": ORIGIN + "/"},
        credentials | {"Origin": "https://other.invalid:8448"},
        credentials | {"Tailscale-User-Login": "another"},
    ):
        response = browser.post(START, base_url=backend, data=form, headers=headers)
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
        denied = browser.get(path, base_url=backend, headers=credentials)
        assert "X-Chess-Release" not in denied.headers
        assert denied.status_code == 403 and denied.headers["Cache-Control"] == "no-store"
