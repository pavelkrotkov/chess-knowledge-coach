"""Exercise guarded links and measure SQL work with a fixed defense page."""

from collections import Counter

import pytest

from chess_coach import related_transfer_current, unified_source_current
from chess_coach.decision_inspection import inspect_decision
from chess_coach.deep_selection import select_deep
from chess_coach.evidence_review import review_evidence
from chess_coach.unified_defense_resume import resume
from chess_coach.unified_session_recent import recent
from chess_coach.unified_sessions import start
from tests.fork_defense_history import RESUME, another, link
from tests.fork_defense_schedule import (
    LEARNER,
    LIBRARY,
    MOVE,
    START,
    VERSION,
    browser,
    count,
    forms,
    get,
    play,
    post,
    scheduled,
)


def rehearsal_links(db, evidence, patch):
    client = browser(db)
    other = browser(db, "other_learner")
    page = get(client, LIBRARY)
    (rehearsal,) = [f for f in forms(page, START) if "training" not in f]
    (offer,) = scheduled(client, LIBRARY)
    active, queued, enrolled = [post(client, START, f) for f in (rehearsal, rehearsal, offer)]
    play(client, queued)
    (move,) = forms(get(client, active), MOVE)
    (hint,) = forms(get(client, active), "/unified/hint")
    old = (active, queued, enrolled)
    page = get(client, "/library")
    assert all(url in page for url in old)
    assert all(url not in get(other, "/library") for url in old)
    unfinished = link(page, RESUME)
    page = get(client, unfinished)
    assert enrolled in page and active not in page and queued not in page
    get(other, active, 404)
    review_url = f"/evidence/{evidence}/review"
    (review,) = forms(get(client, f"/evidence/{evidence}"), review_url)
    post(client, review_url, review | {"decision": "accept"})
    for url in old:
        get(client, url, 404)
    post(client, MOVE, move | {"move": "a1b1"}, 400)
    post(client, "/unified/hint", hint, 400)
    post(client, START, offer, 400)
    page = get(client, "/library")
    assert "No attempts to show in this recent preview." in page
    assert all(url not in page for url in old)
    assert enrolled not in get(client, unfinished)
    (fresh,) = scheduled(client, LIBRARY)
    new = post(client, START, fresh)
    assert forms(get(client, new), MOVE)
    assert link(get(client, unfinished), "Resume scheduled defense") == new
    page = get(client, "/library")
    assert new in page and all(url not in page for url in old)
    assert count(db, "objective_requests") == 1 and count(db, "training_attempts") == 0


def _start(db, key, attempt, training=True):
    start(
        db,
        attempt_id=attempt,
        subject=LEARNER,
        source_type="own-game",
        version=VERSION,
        key=str(key),
        training=training,
    )


def mixed_page(db, evidence, patch):
    second = another(db, 2)
    _start(db, evidence, "a")
    _start(db, evidence, "b", False)
    _start(db, second, "c")
    review_evidence(db, evidence, decision="accept", actor="fixture")
    _start(db, evidence, "d")
    _start(db, evidence, "e", False)
    _start(db, second, "f", False)
    _start(db, second, "g", False)

    resolve = unified_source_current.resolve_source
    transfer = related_transfer_current.require_current
    calls = Counter()
    guards = []

    def counted(connection, kind, version, key, **kwargs):
        assert connection.connection.in_transaction
        calls[key] += 1
        return resolve(connection, kind, version, key, **kwargs)

    def checked(connection, row, *args, **kwargs):
        guards.append(row["attempt_id"])
        if row["attempt_id"] == "f":
            raise ValueError("attempt binding changed")
        transfer(connection, row, *args, **kwargs)

    patch.setattr(unified_source_current, "resolve_source", counted)
    patch.setattr(related_transfer_current, "require_current", checked)
    from chess_coach import unified_defense_resume

    patch.setattr(unified_defense_resume, "PAGE", 2)
    empty, cursor = resume(db, LEARNER, None)
    assert not empty and cursor == "b" and calls == {str(evidence): 1}
    assert [r["attempt_id"] for r in resume(db, LEARNER, cursor)[0]] == ["c", "d"]
    with pytest.raises(ValueError):
        resume(db, "other_learner", cursor)
    patch.setattr(unified_defense_resume, "PAGE", 32)
    for expected in ("cdeg", "cg"):
        for listing, wanted, examined in (
            (recent, expected, "abcdefg"),
            (
                lambda db, owner: resume(db, owner, None)[0],
                expected[:2] if expected == "cdeg" else "c",
                "acd",
            ),
        ):
            calls.clear()
            guards.clear()
            assert [r["attempt_id"] for r in listing(db, LEARNER)] == list(wanted)
            assert calls == {str(evidence): 1, second: 1}
            assert guards == list(examined)
            assert not db.connection.in_transaction
        if expected == "cdeg":
            review_evidence(db, evidence, decision="reject", actor="fixture")


def _steps(db, read):
    steps = 0

    def tick():
        nonlocal steps
        steps += 1
        return 0

    conn = db.connection
    changes = conn.total_changes
    conn.set_progress_handler(tick, 1)
    try:
        result = read()
    finally:
        conn.set_progress_handler(None, 0)
    assert changes == conn.total_changes
    return steps, result


def _measure(db):
    def scheduled_ids():
        attempts, cursor = resume(db, LEARNER, None)
        assert cursor is None
        return [a["attempt_id"] for a in attempts]

    def recent_ids():
        return [a["attempt_id"] for a in recent(db, LEARNER)]

    return [_steps(db, read) for read in (recent_ids, scheduled_ids)]


def _jobs(conn, total):
    # Unrelated current selections on another position and different learner keys.
    conn.executemany(
        """INSERT INTO deep_selection_runs(game_id,learner_key,cheap_run_id,selector_version,
        input_fingerprint,selection_fingerprint,config_json,coverage_json)
        SELECT game_id,?,cheap_run_id,selector_version,input_fingerprint,selection_fingerprint,
        config_json,coverage_json FROM deep_selection_runs WHERE id=1""",
        [(f"other-{i}",) for i in range(total)],
    )
    conn.execute(
        "INSERT INTO deep_selection_current SELECT game_id,learner_key,id FROM deep_selection_runs WHERE id>1"
    )
    conn.execute("""INSERT INTO deep_selection_items SELECT id,2,1,'control','[]'
        FROM deep_selection_runs WHERE id>1""")
    conn.execute("""INSERT INTO deep_analysis_jobs(selection_id,position_id,config_fingerprint,config_json,status)
        SELECT selection_id,position_id,'fixture','{}','pending' FROM deep_selection_items""")
    conn.execute(
        "INSERT INTO deep_analysis_current SELECT selection_id,position_id,id FROM deep_analysis_jobs"
    )
    conn.commit()


def _attempts(conn, runs):
    conn.executemany(
        """INSERT INTO deep_analysis_attempts(job_id,attempt_number,status,detail,comparison,analysis_run_id)
        VALUES(2,?,'interrupted','fixture','unknown',?)""",
        enumerate(runs, 1),
    )
    conn.commit()


def history_work(db, evidence, patch):
    conn = db.connection
    for index, key in enumerate([evidence, *(another(db, i) for i in range(1, 5))]):
        _start(db, key, str(index))
    assert select_deep(db, [1], learner=LEARNER)["selected"] == 1
    before = _measure(db)
    size = 1024
    _jobs(conn, size)
    assert inspect_decision(db, 1, learner=LEARNER)["deep"]["status"] == "pending"
    assert inspect_decision(db, 1, learner="another")["deep"] is None
    jobs = _measure(db)
    conn.executemany(
        "INSERT INTO analysis_runs(game_id,engine,engine_version,config_json) VALUES(1,'fixture','1','{}')",
        [()] * size,
    )
    _attempts(conn, range(6, size + 6))
    attempts = _measure(db)
    for (base, ids), (current, same), (history, again) in zip(before, jobs, attempts, strict=True):
        assert ids == same == again == list("01234")
        # One matching selection can add work. A full scan per source cannot.
        assert current - base < 2 * size
        assert history - current < 10 * size
    # Even a historical, interrupted attempt excludes its run. Other keys survive.
    conn.execute(
        """INSERT INTO deep_analysis_attempts(job_id,attempt_number,status,detail,comparison,analysis_run_id)
        VALUES(2,?,'interrupted','fixture','unknown',1)""",
        (size + 1,),
    )
    conn.commit()
    assert all(ids == list("1234") for _, ids in _measure(db))
    with pytest.raises(ValueError, match="unknown cheap analysis"):
        inspect_decision(db, 1, run_id=1, learner=LEARNER)
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()
