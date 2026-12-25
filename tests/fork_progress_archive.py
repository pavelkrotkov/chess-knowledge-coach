"""Verify private assessment pagination, cursor binding and slow reads."""

import html
import re
from urllib.parse import parse_qs, urlsplit

import pytest

from chess_coach.fork_attempt_cursor import unpack
from tests.objective_fork_support import SUBJECT


def next_link(response):
    match = re.search(rb'href="([^"]+)">Earlier fork assessments</a>', response.data)
    return html.unescape(match.group(1).decode()) if match else None


def attempts(app, client, base, monkeypatch):
    assert client.get("/plan/forks/attempts", base_url=base).status_code == 403
    headers = {"Tailscale-User-Login": "fixture-login"}
    archive = client.get("/plan/forks/attempts", base_url=base, headers=headers)
    assert archive.status_code == 200 and b"Verified" in archive.data
    link = next_link(archive)
    assert link
    # Check subject binding and tampering before following the original link.
    cursor = parse_qs(urlsplit(link).query)["cursor"][0]
    with pytest.raises(ValueError):
        unpack(app.secret_key, "other-subject", cursor)
    assert (
        client.get(
            "/plan/forks/attempts",
            query_string={"cursor": cursor + "x"},
            base_url=base,
            headers=headers,
        ).status_code
        == 400
    )
    _history(client, base, headers, archive, link)
    _slow(app, client, base, headers, monkeypatch)


def _history(client, base, headers, archive, link):
    # The first page also counts toward complete traversal of tied timestamps.
    seen = set(re.findall(rb"legacy-\d+", archive.data))
    for _ in range(15):
        archive = client.get(link, base_url=base, headers=headers)
        assert archive.status_code == 200
        seen.update(re.findall(rb"legacy-\d+", archive.data))
        if b"prior-old-corpus" in archive.data:
            _older(archive)
            break
        link = next_link(archive)
        assert link
    else:
        pytest.fail("older assessment was not reachable")
    assert seen == {f"legacy-{index}".encode() for index in range(181)}


def _older(archive):
    assert b"old-corpus" in archive.data and b"older corpus version" in archive.data
    assert b"Unavailable or stale" in archive.data


def _slow(app, client, base, headers, monkeypatch):
    from chess_coach import fork_attempt_read
    from chess_coach.tactical_course_budget import PreviewUnavailable

    # A failed preview must still advance the cursor past the displayed item.
    with monkeypatch.context() as patch:
        patch.setattr(
            fork_attempt_read,
            "item",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(PreviewUnavailable()),
        )
        slow = client.get("/plan/forks/attempts", base_url=base, headers=headers)
        assert slow.status_code == 200 and b"Outcome unavailable" in slow.data
        assert b"duplicate" in slow.data
        link = next_link(slow)
        assert link
        after = parse_qs(urlsplit(link).query)["cursor"][0]
        assert unpack(app.secret_key, SUBJECT, after)[1] == "duplicate"
        assert client.get(link, base_url=base, headers=headers).status_code == 200
