"""Verify both lesson regeneration and access to older immutable evidence."""

import pytest

from chess_coach import lesson_history, mastery_time, tactical_course, tactical_export, web_views
from chess_coach.evidence_review import review_evidence
from chess_coach.objective_fork_contract import MISS_VERSION
from chess_coach.objective_worker import process
from chess_coach.tactical_course_budget import Budget
from chess_coach.tactical_course_choice import SLICE_SECONDS
from chess_coach.tactical_course_fork_provenance import current
from chess_coach.unified_session_events import show, submit
from chess_coach.unified_sessions import start
from tests.fork_import_games import SUBJECT
from tests.native_pair_probe import Forms

URL = "/recurrence?skill=fork&operation=execute&start=2026-12-{}T00:00:00Z&end=2026-12-16T00:00:00Z&compare_start=2026-11-01T00:00:00Z"


def _save(client, auth, count):
    page = client.get(URL.format("01"), **auth)
    assert page.status_code == 200
    assert f"{count} recorded candidate positions across {count} independent games" in page.text
    assert ("Misses recur across" in page.text) == (count == 2)
    forms = Forms()
    forms.feed(page.text)
    (form,) = [f for f in forms.forms if f.get("period") == "current"]
    response = client.post("/lessons/regenerate", data=form, **auth)
    assert response.status_code == 303
    assert client.get(response.location, **auth).status_code == 200
    return int(response.location.split("/")[-1])


def check_lessons(db, client, auth, ids, sources, *, cross):
    # Agreeing on a period permits one representative. A split between
    # periods cannot tell us where that game belongs, even for the sync copy.
    # A conflicting import cannot displace the clean first game.
    expected = sources or {ids[1] if cross else ids[0]}
    number = _save(client, auth, len(expected))
    lesson = lesson_history.get(db, SUBJECT, number)["lesson"]
    assert {e["evidence_id"] for e in lesson["examples"]} == expected
    assert db.connection.execute("SELECT COUNT(*) FROM evidence_mappings").fetchone()[0] == len(ids)
    if cross:
        _check_split(client, auth, len(ids) - 2)


def _check_split(client, auth, count):
    split = client.get(URL.format("09"), **auth)
    assert split.status_code == 200
    assert split.text.count('class="sample-summary"') == count
    assert "Misses recur across" not in split.text


def historical(db, client, auth, patch, root, path):
    # Recreate the former behavior only during preparation. All source,
    # lineage, chapter, hash and owner checks still run on the real games.
    with patch.context() as legacy:
        legacy.setattr(
            "chess_coach.fork_import_identity._provider", lambda row, _: row["source_id"]
        )
        preview = tactical_course.build(db, SUBJECT, "test", selected=["fork:execute"])
        saved = tactical_export.build(
            db, SUBJECT, "test", preview, Budget(db, slice_seconds=SLICE_SECONDS)
        )
        number = _save(client, auth, 2)
    with pytest.raises(ValueError, match="independent fork games"):
        tactical_export.build(db, SUBJECT, "test", preview, Budget(db, slice_seconds=SLICE_SECONDS))
    current(root, path, SUBJECT, "test", saved, saved["export_sha256"], preview["kind"])
    assert client.get(f"/lessons/{number}", **auth).status_code == 200
    assert len(lesson_history.get(db, SUBJECT, number)["lesson"]["examples"]) == 2


def check_review(db, client, auth, evidence):
    # A single verified source can still be scheduled from the library.
    start(
        db,
        attempt_id="review",
        subject=SUBJECT,
        source_type="own-game",
        version=MISS_VERSION,
        key=str(evidence),
        training=True,
    )
    submit(db, "review", SUBJECT, event_id="answer", move="e7d6")
    assert process(db, SUBJECT)["outcomes"] == {"incorrect": 1}
    receipt = show(db, "review", SUBJECT)["learning"]
    # Keep the scheduler row consistent with the immutable receipt.
    # Move the plan clock to the review instead of rewriting its due time.
    due = mastery_time.parse_utc(receipt["due"])
    daily = web_views.daily_plan
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(web_views, "daily_plan", lambda db, **kw: daily(db, as_of=due, **kw))
        plan = client.get("/plan?goal=fork&minutes=5", **auth)
    assert plan.status_code == 200
    assert f'name="item_id" value="{receipt["item_id"]}"' in plan.text
    assert show(db, "review", SUBJECT)["learning"] == receipt


def changed_review(db, preview, source):
    # Start with a legitimate preview and invalidate one of its sources.
    # Even a fresh export budget must revalidate the recorded bindings.
    review_evidence(db, source, decision="reject", actor="fixture_reviewer")
    with pytest.raises(ValueError, match="supporting source unavailable"):
        tactical_export.build(db, SUBJECT, "test", preview, Budget(db, slice_seconds=SLICE_SECONDS))
