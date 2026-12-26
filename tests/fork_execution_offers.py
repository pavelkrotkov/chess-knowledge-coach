"""Use live Library offers and advance synthetic time through real due boundaries."""

import json
import subprocess
import sys
from datetime import UTC, datetime

from chess_coach.objective_fork_contract import MISS_VERSION
from tests.fork_defense_schedule import START, Clock, count, get, post
from tests.fork_execution_support import (
    LIBRARY,
    PLAN,
    _link,
    _scheduled,
)
from tests.objective_fork_support import SUBJECT

ATTEMPT = "round/1"


def current_offer(client, headers, fork):
    # The original offer preceded acceptance of this evidence. Refresh the
    # exact scheduled form after the review, retaining its new snapshot.
    from tests.fork_defense_schedule import forms as scheduled_forms

    library = client.get("/library?family=fork", base_url="https://coach.invalid", headers=headers)
    (current,) = [
        form
        for form in scheduled_forms(library.get_data(as_text=True), "/unified/start")
        if form.get("training")
        and form.get("version") == MISS_VERSION
        and form["key"] == fork["source_key"]
    ]
    assert current["snapshot"].split(".")[0] != fork["snapshot"]
    return current


def _cli(db, name):
    args = [
        "start-unified",
        "--subject",
        SUBJECT,
        "--source",
        "own-game",
        "--version",
        MISS_VERSION,
        "--key",
        "1",
        "--training",
        "--attempt",
        name,
    ]
    result = subprocess.run(
        [sys.executable, "-B", "-m", "chess_coach.cli", "--db", str(db.path), *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return json.loads(result.stdout)


def _begin(db, client):
    (offer,) = _scheduled(get(client, LIBRARY))
    assert _cli(db, ATTEMPT)["attempt_id"] == ATTEMPT
    resumed = _cli(db, "fresh")
    assert (resumed["attempt_id"], resumed["scheduled_action"]) == (ATTEMPT, "resume")
    # The CLI subprocess uses wall time. Start the browser clock after enrollment.
    Clock.at = datetime.now(UTC)
    url = _link(get(client, PLAN), "Resume scheduled fork")
    assert _link(get(client, LIBRARY), "Resume scheduled fork") == url
    assert url in get(client, "/library")
    post(client, START, offer | {"snapshot": offer["snapshot"] + "!"}, 400)
    post(client, START, offer | {"csrf": "wrong"}, 403)
    assert post(client, START, offer) == url
    assert count(db, "unified_sessions") == 1
    return url, offer


def at_due(monkeypatch, receipt):
    # Changing the card's due column would leave the receipt inconsistent.
    from chess_coach import unified_session_state, web_views

    monkeypatch.setattr(Clock, "at", datetime.fromisoformat(receipt["due"]))
    monkeypatch.setattr(unified_session_state, "datetime", Clock)
    daily = web_views.daily_plan
    monkeypatch.setattr(web_views, "daily_plan", lambda db, **kw: daily(db, as_of=Clock.at, **kw))
    return Clock


def resume_miss(db, resumed, source):
    from chess_coach.unified_sessions import start
    from tests.test_unified_sessions import token

    # The browser already enrolled this review. Submit against its exact ID.
    resumed_id = token(resumed, "attempt")
    reused = start(db, attempt_id="fork-learning-miss", **source)
    assert reused["attempt_id"] == resumed_id and reused["scheduled_action"] == "resume"
    return resumed_id
