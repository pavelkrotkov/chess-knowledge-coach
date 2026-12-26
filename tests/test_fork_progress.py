"""Compare certified fork attempts without modifying learning state."""

import re
from contextlib import closing

from chess_coach import related_fork_cache
from chess_coach.fork_progress_report import report
from chess_coach.tactical_course_budget import PreviewUnavailable
from chess_coach.web import create_app
from tests.fork_progress_archive import attempts
from tests.fork_progress_fixture import seed
from tests.fork_progress_samples import samples
from tests.fork_progress_windows import windows
from tests.fork_repeat_aliases import aliases
from tests.fork_repeat_checks import regressions
from tests.fork_repeat_order import grade_order
from tests.fork_repeat_workflow import workflow
from tests.objective_fork_support import SUBJECT, owned_fork


def test_certified_fork_progress_workflow(tmp_path, monkeypatch):
    # Each identity pair owns its scan cache and a fresh saved review clock.
    aliases(tmp_path / "identities", monkeypatch)
    regressions(tmp_path, monkeypatch)
    grade_order(tmp_path / "grade-order", monkeypatch)
    workflow(tmp_path, monkeypatch)
    # Keep one graded corpus across the report, archive and invalidation checks.
    path = tmp_path / "progress.sqlite"
    db, evidence = owned_fork(path, monkeypatch, "f6g5")
    with closing(db):
        original = seed(db, evidence, monkeypatch)
        samples(db, monkeypatch)
        app, client, base = _page(db, path, monkeypatch)
        windows(db, original, monkeypatch, client, base)
        attempts(app, client, base, monkeypatch)
        _failures(db, evidence, path, client, base, monkeypatch)


def _page(db, path, monkeypatch):
    app = create_app(
        db_path=path,
        subject=SUBJECT,
        actor="fixture",
        corpus="progress",
        login="fixture-login",
        origin="https://coach.invalid",
    )
    client = app.test_client()
    from chess_coach.fork_attempt_page import page as attempts_page

    # Changing the active corpus must preserve the earlier verified outcomes.
    older_page = attempts_page(db, SUBJECT, "newer-corpus", app.secret_key, None)
    assert any(entry["older"] and entry["status"] == "correct" for entry in older_page["items"])
    base = "https://coach.invalid"
    assert client.get("/plan/forks/progress", base_url=base).status_code == 403
    page = client.get(
        "/plan/forks/progress", base_url=base, headers={"Tailscale-User-Login": "fixture-login"}
    )
    _content(page)
    _withheld(client, base, monkeypatch)
    return app, client, base


def _content(page):
    assert page.status_code == 200
    assert b"higher in the recent sample" in page.data
    assert b"/plan/forks/next" in page.data and b"/game-samples/knight-forks" in page.data
    # Links may identify a practice surface without revealing puzzle keys or solutions.
    assert b"synthetic-" not in page.data
    assert not re.search(rb"(?<![A-Za-z0-9_-])b5c7(?![A-Za-z0-9_-])", page.data)
    assert b"/plan/forks/attempts" in page.data


def _withheld(client, base, monkeypatch):
    # Missing exposure coverage disqualifies both groups for comparison.
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.tactical_exposure_check.coverage", lambda _: None)
        withheld = client.get(
            "/plan/forks/progress", base_url=base, headers={"Tailscale-User-Login": "fixture-login"}
        )
        assert withheld.data.count(b"10 excluded from the outcome counts") == 2
        assert withheld.data.count(b"exposure coverage unavailable") == 20
        assert b"higher in the recent sample" not in withheld.data


def _failures(db, evidence, path, client, base, monkeypatch):
    import sqlite3

    from chess_coach import fork_progress_report

    original_source = related_fork_cache.source_for_evidence

    def changed_source(*args, **kwargs):
        source = original_source(*args, **kwargs)
        # A second connection changes the data version during the source read.
        with sqlite3.connect(path) as other:
            other.execute("UPDATE games SET event=event WHERE id=1")
        return source

    with monkeypatch.context() as patch:
        patch.setattr(related_fork_cache, "source_for_evidence", changed_source)
        changed = client.get(
            "/plan/forks/progress",
            base_url=base,
            headers={"Tailscale-User-Login": "fixture-login"},
        )
        assert changed.status_code == 200 and b"checks were incomplete" in changed.data
        assert b"Sources changed during this check. Please retry." in changed.data
        assert b"higher in the recent sample" not in changed.data

    with monkeypatch.context() as patch:
        patch.setattr(
            fork_progress_report,
            "select",
            lambda *_args: (_ for _ in ()).throw(PreviewUnavailable()),
        )
        assert report(db, SUBJECT, "progress")["status"] == "incomplete"

    from chess_coach.evidence_review import review_evidence

    # Reject last because the entire sample depends on this source.
    review_evidence(db, evidence, decision="reject", actor="fixture_reviewer")
    stale = report(db, SUBJECT, "progress")
    assert stale["direction"] is None
    assert stale["earlier"]["counts"]["stale"] == stale["recent"]["counts"]["stale"] == 10
