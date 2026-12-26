"""Check source links and counts at the public boundaries of a private fixture."""

import re
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from chess_coach import coaching_report, tactical_course, tactical_export
from chess_coach.db import Database
from chess_coach.tactical_course_budget import Budget
from chess_coach.tactical_course_choice import SLICE_SECONDS
from chess_coach.web import create_app
from tests import fork_import_claims
from tests.capture_certificate_fixture import project
from tests.fork_import_games import OTHER, SITE, SUBJECT, Game, add, clock
from tests.fork_import_lessons import changed_review, check_lessons, check_review, historical
from tests.native_pair_probe import Forms

BASE = "https://coach.invalid"
AUTH = {"base_url": BASE, "headers": {"Tailscale-User-Login": "fixture-login", "Origin": BASE}}


def _client(path):
    return create_app(
        db_path=path,
        subject=SUBJECT,
        actor="fixture_reviewer",
        corpus="test",
        login="fixture-login",
        origin=BASE,
    ).test_client()


def _check_plan(client, expected):
    page = client.get("/plan?goal=fork&minutes=5", **AUTH)
    assert page.status_code == 200
    assert re.findall(r"Provisional diagnostic from (\d+) independent games", page.text) == (
        ["2"] if expected else []
    )
    forms = Forms()
    forms.feed(page.text)
    sources = [int(f["key"]) for f in forms.forms if f.get("source_type") == "own-game"]
    assert len(sources) == bool(expected)
    assert set(sources) <= expected


def _check_coaching(db, client, expected):
    page = client.get("/coaching?pattern=fork.execute", **AUTH)
    assert page.status_code == 200
    assert ("Rehearse this fork" in page.text) == bool(expected)
    assert not coaching_report.report(db, "other_owner")["groups"]
    groups = coaching_report.report(db, SUBJECT)["groups"]
    assert [g["miss_games"] for g in groups] == ([2] if expected else [])
    if groups:
        assert {e["evidence_id"] for e in groups[0]["lesson"]["examples"]} == expected


def _check_course(db, expected):
    # A selected practice request can return an empty preview. No export
    # should be possible from that preview, even with a fresh budget.
    preview = tactical_course.build(db, SUBJECT, "test", selected=["fork:execute"])
    body = preview["preview"]
    assert len(body["chapters"]) == len(expected)
    assert [p["independent_games"] for p in body["patterns"]] == ([2] if expected else [])
    budget = Budget(db, slice_seconds=SLICE_SECONDS)
    if not expected:
        with pytest.raises(ValueError, match="pattern count"):
            tactical_export.build(db, SUBJECT, "test", preview, budget)
        return
    result = tactical_export.build(db, SUBJECT, "test", preview, budget)
    (pattern,) = result["export"]["patterns"]
    assert pattern["independent_games"] == 2
    assert {s["evidence_id"] for s in pattern["supporting_sources"]} == expected
    return preview


def _case(tmp_path, patch, games, expected, name):
    root, path = project(tmp_path, name)
    with closing(Database(path)) as db:
        db.initialize()
        clock(patch, 15 if name.startswith("cross") else 12)
        ids = [add(db, patch, game) for game in games]
        client = _client(path)
        sources = {ids[index] for index in expected}
        _check_plan(client, sources)
        _check_coaching(db, client, sources)
        preview = _check_course(db, sources)
        if name == "distinct":
            changed_review(db, preview, ids[0])
        if name == "cross":
            historical(db, client, AUTH, patch, root, path)
        if name.startswith(("cross", "claims-")):
            check_lessons(db, client, AUTH, ids, sources, cross=name.startswith("cross"))
        # Check import mappings before practice creates its own evidence.
        review = {
            "alias": ids[0],
            "claims-Site-first-cli": ids[1],
            "claims-sole-site": ids[1],
        }
        if name in review:
            check_review(db, client, AUTH, review[name])


def exercise(tmp_path, monkeypatch):
    first = Game(1)
    alias = Game(2, SITE + "xyZ9/white")
    distinct = Game(3, OTHER, True, "different")
    cross = [Game(1, SITE + "xyZ9/black", True), Game(13, SITE, True, sync=True)]
    # These batches include an old same-time replay, a changed final reply,
    # an extension, and independent games with identical or mirrored moves.
    cases = {
        "date": ([first, Game(2)], ()),
        "alias": ([first, alias], ()),
        "same-time": ([first, replace(alias, day=1)], ()),
        "extension": ([first, replace(alias, moves="f6g5 e8d7 b5c7")], ()),
        "reply": ([first, replace(alias, moves="f6g5 e8f7")], ()),
        "distinct": ([first, distinct], (0, 1)),
        "third": ([first, alias, distinct], (0, 2)),
        "competing": ([first, Game(2, OTHER, sync=True, game_id="AbCd1234")], ()),
        # Neither the Site nor the sync ID can overrule a competing claim.
        "competing-reverse": ([Game(2, SITE, sync=True, game_id="AbCd1235"), first], ()),
        "missing": ([Game(2, "?"), first], ()),
        "local": ([Game(1, "?"), Game(2, "?")], ()),
        "truncated": ([first, Game(2, SITE + "xy")], ()),
        "qualified": ([Game(2, OTHER), Game(3, "?"), first], (0, 2)),
        "cross": (cross, ()),
        "cross-third": ([*cross, Game(3, OTHER, opponent="different")], (1, 2)),
        "cross-reverse": ([*reversed(cross), Game(3, OTHER, opponent="different")], (0, 2)),
    }
    cases.update(fork_import_claims.cases())
    # Ensure failures identify the exact route and each case restores its
    # own clock and engine even when one of the browser assertions fails.
    for name, (games, expected) in cases.items():
        # Release each synthetic database after its browser and export checks.
        with TemporaryDirectory(dir=tmp_path) as directory, monkeypatch.context() as patch:
            try:
                _case(Path(directory), patch, games, expected, name)
            except Exception as error:
                raise AssertionError(f"fork imports failed for {name}") from error
