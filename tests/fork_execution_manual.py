"""Refuse manual review after both settled and interrupted verification."""

import subprocess
import sys
from datetime import timedelta

import pytest

from chess_coach import (
    training,
)
from chess_coach.objective_worker import process
from chess_coach.unified_training_complete import complete
from tests.fork_defense_schedule import MOVE, START, Clock, browser, count, forms, get, post
from tests.fork_execution_support import LIBRARY, _interrupt, _scheduled, _state
from tests.objective_fork_support import SUBJECT


def _cli(db, item):
    # Run the actual parser, database initialization and command on a fresh connection.
    code = """
import sys
from datetime import datetime
from chess_coach import cli, training_review
from tests.fork_defense_schedule import Clock
Clock.at = datetime.fromisoformat(sys.argv.pop(1))
training_review.datetime = Clock
cli.main()
"""
    return subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            code,
            Clock.at.isoformat(),
            "--db",
            str(db.path),
            "review-training",
            str(item),
            "good",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _deny(db):
    before = _state(db)
    result = _cli(db, 1)
    assert result.returncode and "verified practice attempt" in result.stderr
    with pytest.raises(ValueError, match="verified practice attempt"):
        training.review_item(db, 1, "good", reviewed_at=Clock.at)
    with (
        training.training_transaction(db),
        pytest.raises(ValueError, match="verified practice attempt"),
    ):
        training.review_item_in_transaction(db, 1, "again")
    assert _state(db) == before


def manual(db, patch, *, interrupted):
    client = browser(db, SUBJECT)
    (form,) = _scheduled(get(client, LIBRARY))
    url = post(client, START, form)
    attempt = url.split("/")[-1]
    (answer,) = forms(get(client, url), MOVE)
    if interrupted:
        Clock.at += timedelta(seconds=1)
    assert post(client, MOVE, answer | {"move": "e7d6" if interrupted else "b5d6"}) == url
    if interrupted:
        Clock.at += timedelta(seconds=1)
        _interrupt(db, patch, "incorrect")
        assert count(db, "evidence_mappings") == 1
    else:
        assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
        first = complete(db, attempt, SUBJECT)
        assert first["due"] == (Clock.at + timedelta(minutes=10)).isoformat()
    _refusal(db, attempt, interrupted)


def _refusal(db, attempt, interrupted):
    # The completed case is one second past the answer. The interrupted case
    # is three seconds past launch with no learning receipt yet.
    Clock.at += timedelta(seconds=1)
    _deny(db)
    receipt = complete(db, attempt, SUBJECT)
    assert receipt["rating"] == ("again" if interrupted else "good")
    assert complete(db, attempt, SUBJECT) == receipt
    assert count(db, "training_attempts") == count(db, "unified_training_completions") == 1
    assert count(db, "evidence_mappings") == 2
    # The manual command must still work for an unrelated training source.
    item = training.create_training_item(
        db, source_type="puzzle", source_ref="fixture", skill="fork", operation="execute"
    )
    assert _cli(db, item).returncode == 0
    assert count(db, "training_attempts") == 2
