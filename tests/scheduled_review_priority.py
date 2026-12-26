"""Follow the private timing form after two different exercises return due."""

import re
from contextlib import closing
from datetime import datetime, timedelta

from chess_coach import scheduled_review_timing, web_capture_plan
from chess_coach.db import Database
from chess_coach.objective_worker import process
from chess_coach.public_training import import_collection
from chess_coach.unified_training_complete import complete
from tests.fork_execution_games import _games
from tests.fork_execution_support import LIBRARY, T, _integrity, _state
from tests.objective_fork_support import SUBJECT, owned_fork
from tests.promotion_forms import ORIGIN, _clients, _clock, _daily, _forms, _get, _play, _post
from tests.promotion_offer_due import _counts
from tests.scheduled_review_bounds import _queries
from tests.test_objective_promotion import CONTENT, MANIFEST, ROOT

PAGE = "/plan/captures"
SECOND = timedelta(seconds=1)


def _seed(db, patch, mixed):
    db.initialize()
    if mixed:
        assert import_collection(db, CONTENT, CONTENT, MANIFEST, project_root=ROOT)["accepted"] == 8
    for index in (1,) if mixed else (1, 2):
        with patch.context() as engine:
            game, _ = owned_fork(":memory:", engine, "f6g5", mirrored=index == 2)
            with closing(game):
                _games(
                    db,
                    [index],
                    source=game.connection.execute("SELECT pgn FROM games").fetchone()[0],
                )


def _review(db, client, patch, key, at):
    _clock(patch, at)
    if key == "direct-white":
        offer = _daily(client, key)
        move = "a7a8n"
    else:
        (offer,) = [
            f
            for f in _forms(_get(client, LIBRARY), "start")
            if f.get("key") == key and f.get("training") == "1"
        ]
        move = {"1": "b5c7", "2": "b4c2"}[key]
    url = _post(client, "start", offer)
    _clock(patch, at + SECOND)
    fields = _play(client, url, move)
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    receipt = complete(db, fields["attempt"], SUBJECT)
    assert receipt["rating"] == "good"
    return url, datetime.fromisoformat(receipt["due"])


def _history(db, client, patch, mixed):
    start = T.replace(microsecond=0)
    keys = ("direct-white", "1") if mixed else ("1", "2")
    originals = [_review(db, client, patch, key, start + i * SECOND) for i, key in enumerate(keys)]
    comparisons = []
    for i, (prior, due) in enumerate(originals):
        assert due == start + timedelta(minutes=10, seconds=i + 1)
        at = due + i * SECOND
        current, _ = _review(db, client, patch, keys[i], at)
        comparisons.append((current, prior, due, at + SECOND))
    _counts(db, 2, 4, 4, 4)
    return comparisons


def _comparison(page, other, expected, family):
    current, prior, due, when = expected
    assert "1 first review, 0 assisted without a schedule update, 2 unknown" in page
    assert "0 before due and 1 on or after due" in page
    assert f"{family} · {when.isoformat()}" in page
    assert f"scheduled this for {due.isoformat()}" in page
    assert re.findall(r'href="(/unified/[^"]+)"', page) == [current, prior]
    for link in (current, prior):
        assert "Next review:" in _get(other, link)


def _invalid(client, patch, url, fork):
    assert client.get(url, base_url=ORIGIN).status_code == 403
    for invalid in (PAGE + "?check_first=bad", url + "&check_first=bad"):
        page = _get(client, invalid)
        assert "Checks ran in the default order" in page
        _comparison(page, client, fork, "Fork")
    with patch.context() as foreign:
        foreign.setitem(client.application.config, "SUBJECT", SUBJECT.upper())
        page = _get(client, url)
        assert "Checks ran in the default order" in page
        assert "sessions inspected · 0" in page and "/unified/" not in page


def _predecessor(client, patch, url, fork):
    # Change only read results. The oldest session and grade are the
    # promotion predecessor. The fork immediately follows it in both windows.
    windows = scheduled_review_timing.windows

    for fault in ("missing", "malformed", "tie", "unlinked"):

        def damaged(db, subject, mode=fault):
            sessions, grades, limited, cutoff = windows(db, subject)
            if mode == "missing":
                sessions.pop()
            elif mode == "malformed":
                sessions[-1] = dict(sessions[-1], response_json="{}")
            elif mode == "tie":
                grades[-1] = dict(grades[-1], reviewed_at=grades[1]["reviewed_at"])
            else:
                # Reassign the intervening write to promotion in the read
                # projection. It has no corresponding promotion receipt.
                grades[2] = dict(grades[2], item_id=grades[-1]["item_id"])
            return sessions, grades, limited, cutoff

        with patch.context() as scoped:
            scoped.setattr(scheduled_review_timing, "windows", damaged)
            page = _get(client, url)
            if fault == "missing":
                assert "Checks ran in the default order" in page
                assert "sessions inspected · 3" in page and "1 unknown" in page
                assert re.findall(r'href="(/unified/[^"]+)"', page) == list(fork[:2])
            else:
                assert "Checked first · Promotion" in page
                assert "No comparable completions" in page and "/unified/" not in page


def _inspect(db, client, other, patch, mixed, pairs):
    before = _state(db)
    version = web_capture_plan.version(db)
    commands = []
    reader = web_capture_plan._reader

    def traced(database):
        private = reader(database)
        private.connection.set_trace_callback(commands.append)
        return private

    patch.setattr(web_capture_plan, "_reader", traced)
    costs = []
    original = web_capture_plan.timing_report

    def measured(points, *args):
        result = original(points, *args)
        costs.append(100 - points.remaining)
        return result

    patch.setattr(web_capture_plan, "timing_report", measured)

    def read(url, units):
        commands.clear()
        costs.clear()
        page = _get(client, url)
        assert costs == [units]
        _queries(commands)
        assert "sessions inspected · 4. Completion receipts · 4" in page
        assert "The lookup limit prevented some checks" in page
        return page

    default = read(PAGE, 98 if mixed else 100)
    if mixed:
        _comparison(default, other, pairs[1], "Fork")
    else:
        assert "4 unknown" in default and "/unified/" not in default
    assert '<form method="get" action="/plan/captures#review-timing">' in default
    assert 'name="check_first"' in default
    choices = re.findall(r'<option value="([a-f0-9]+)"[^>]*>([^<]+)</option>', default)
    assert len(choices) == 2
    for i, (token, label) in enumerate(reversed(choices)):
        family = "Promotion" if mixed and not i else "Fork"
        assert family in label and ("Black" if i and not mixed else "White") in label
        assert (pairs[i][3] - SECOND).strftime("%Y-%m-%d %H:%M:%S") in label
        url = PAGE + "?check_first=" + token
        page = read(url, 100 if family == "Promotion" else 98)
        assert f'value="{token}" selected' in page
        _comparison(page, other, pairs[i], family)
        if family == "Promotion":
            _invalid(client, patch, url, pairs[1])
            _predecessor(client, patch, url, pairs[1])
    assert web_capture_plan.version(db) == version and _state(db) == before
    _integrity(db)


def priority(tmp_path, monkeypatch):
    for mixed in (True, False):
        path = tmp_path / f"priority-{mixed}.sqlite"
        with monkeypatch.context() as patch, closing(Database(path)) as db:
            _seed(db, patch, mixed)
            client, other = _clients(path, tmp_path)
            pairs = _history(db, client, patch, mixed)
            _inspect(db, client, other, patch, mixed, pairs)
