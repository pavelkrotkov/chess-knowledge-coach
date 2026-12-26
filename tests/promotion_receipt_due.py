"""Check the current card when a learner revisits an assisted result."""

from datetime import timedelta

from tests.promotion_forms import LOGIN, ORIGIN, _clock, _daily, _forms, _get, _post
from tests.promotion_offer_due import _counts, _offer


def _check_owner(client, patch, url):
    with patch.context() as foreign:
        foreign.setitem(client.application.config, "SUBJECT", "other_learner")
        response = client.get(url, base_url=ORIGIN, headers=LOGIN)
        assert response.status_code == 404
        assert b"Retry without assistance" not in response.data


def _waiting(db, other, url, due):
    # The authenticated GET uses its own connection. A committed change
    # there would advance the observer's SQLite data version.
    version = db.connection.execute("PRAGMA data_version").fetchone()[0]
    page = _get(other, url)
    assert "No evidence or schedule update was recorded" in page
    assert "Retry without assistance" not in page and not list(_forms(page, "start"))
    assert f"{due:%Y-%m-%d %H:%M:%S} UTC" in page
    assert db.connection.execute("PRAGMA data_version").fetchone()[0] == version


def _boundary(db, first, other, patch, url, retry, stale, due, forced):
    cards, grades = (3, 3) if forced else (1, 2)
    _check_owner(other, patch, url)
    for delta in (timedelta(minutes=1), timedelta(microseconds=1)):
        _clock(patch, due - delta)
        _waiting(db, other, url, due)
        _post(first, "start", stale, 400)
        _counts(db, cards, grades + 1, grades, grades + 1)
    _clock(patch, due)
    # At equality all three entry points must agree on one fresh attempt.
    (form,) = _forms(_get(first, url), "start")
    assert form == stale
    fresh = _post(first, "start", form)
    assert fresh not in (url, retry)
    assert _post(other, "start", _daily(other, form["key"])) == fresh
    assert _post(other, "start", _offer(other, form["key"])) == fresh
    (active,) = _forms(_get(other, url), "start")
    assert _post(other, "start", active) == fresh
    _counts(db, cards, grades + 2, grades, grades + 1)
