"""Exercise real schedule and receipt links beyond both browser previews."""

import re
import sqlite3
import sys
from contextvars import Context
from datetime import timedelta
from html import unescape

import pytest

from chess_coach import fork_defense_detector, unified_defense_history, unified_defense_schedule
from chess_coach.ingest import ingest_pgn
from chess_coach.objective_fork_defense_contract import VERSION
from chess_coach.objective_worker import process
from chess_coach.pipeline_config import PipelineConfig
from chess_coach.pipeline_inputs import engine_identity, game_input
from chess_coach.pipeline_work import run_analysis
from chess_coach.unified_sessions import start
from tests.fork_defense_schedule import (
    GAMES,
    LEARNER,
    LIBRARY,
    MOVE,
    PLAN,
    START,
    Clock,
    browser,
    count,
    forms,
    get,
    play,
    post,
    scheduled,
)

PLANS = ("/plan", PLAN, PLAN + "&minutes=1")
MORE = "Continue checking defense history"
RESUME = "Find unfinished fork defenses"


def link(page, label):
    (url,) = re.findall(r'href="([^"]+)">' + label + "</a>", page)
    return unescape(url)


def grade(db, client, form):
    url = post(client, START, form)
    play(client, url)
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    return url


def source(db, pgn, detector=fork_defense_detector):
    assert ingest_pgn(db, pgn)["games"] == 1
    game = count(db, "games")
    config = PipelineConfig(
        learner=LEARNER,
        engine_path=sys.executable,
        nodes=100,
        deep_enabled=False,
        material_max_decisions=1,
    )
    result = run_analysis(db, game, game_input(db, game), config, engine_identity(sys.executable))
    assert result["status"] == "complete"
    position = db.connection.execute(
        "SELECT id FROM positions WHERE game_id=? ORDER BY ply LIMIT 1", (game,)
    ).fetchone()[0]
    return str(detector.process_decision(db, position, LEARNER)["evidence_ids"][0])


def another(db, number):
    pgn = db.connection.execute("SELECT pgn FROM games WHERE id=1").fetchone()[0]
    return source(
        db,
        pgn.replace("fixture_opponent", f"opponent{number}").replace(
            "2026.01.01", f"2026.02.{number:02}"
        ),
    )


def rehearse(db, key, n):
    for index in range(n):
        start(
            db,
            attempt_id=f"practice-{index:04}",
            subject=LEARNER,
            source_type="own-game",
            version=VERSION,
            key=str(key),
        )


def interleave(db, client, patch, offer):
    from chess_coach.db import Database

    other = Database(db.path)
    original = unified_defense_schedule.admit
    locked = []

    def second():
        start(
            other,
            attempt_id="competing",
            subject=LEARNER,
            source_type="own-game",
            version=VERSION,
            key=offer["key"],
            training=True,
            item_id=int(offer["item_id"]),
            defense_cursor=offer.get("defense_cursor"),
        )

    def check(*args, **kwargs):
        original(*args, **kwargs)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            second()
        locked.append(True)

    try:
        with patch.context() as race:
            race.setattr(unified_defense_schedule, "admit", check)
            url = post(client, START, offer)
        assert locked == [True]
        with pytest.raises(ValueError):
            second()
        assert not db.connection.execute(
            "SELECT 1 FROM unified_sessions WHERE attempt_id='competing'"
        ).fetchone()
        return url
    finally:
        other.close()


def long_history(db, evidence, patch):
    client = browser(db)
    games = get(client, GAMES)
    (first,) = scheduled(client, LIBRARY)
    one = post(client, START, first)
    rehearse(db, evidence, 257)
    assert link(get(client, LIBRARY), "Resume scheduled defense") == one
    post(client, START, first, 400)
    play(client, one)
    assert link(get(client, LIBRARY), "Check pending defense") == one
    competing_publication(db)
    assert "No evidence on this page" in get(browser(db, "other_learner"), "/evidence")
    patch.setattr(Clock, "at", Clock.at + timedelta(minutes=10))
    for url in (LIBRARY, *PLANS):
        (offer,) = scheduled(client, url)
        assert offer["key"] == str(evidence)
    hinted = interleave(db, client, patch, offer)
    action = "/unified/hint"
    (hint,) = forms(get(client, hinted), action)
    post(client, action, hint)
    play(client, hinted)
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    (retry,) = forms(get(client, hinted), START)
    two = grade(db, client, retry)
    earlier = link(get(client, two), "Previous defense review")
    assert earlier == one and "Verified correct" in get(client, earlier)
    assert count(db, "training_attempts") == 2
    assert count(db, "unified_training_enrollments") == 3
    assert get(browser(db), GAMES) == games
    detail = link(get(client, two).split("Learning result:", 1)[1], "Evidence")
    (review,) = forms(get(client, detail), detail + "/review")
    assert post(client, detail + "/review", review | {"decision": "accept"}) == detail
    assert "accept -" in get(client, detail)
    receipt = get(client, two)
    assert "was unreviewed when recorded" in receipt and "is unreviewed" not in receipt


def displaced(db, evidence, patch):
    client = browser(db)
    (first,) = scheduled(client, LIBRARY)
    attempt = post(client, START, first)
    for number in range(1, 11):
        new_key = another(db, number)
    patch.setattr(Clock, "at", Clock.at + timedelta(seconds=1))
    rehearse(db, new_key, 65)
    assert attempt not in get(client, LIBRARY) and attempt not in get(client, "/library")
    assert all(f["key"] != str(evidence) for f in scheduled(client, LIBRARY))
    other = browser(db, "other_learner")
    for page, label in [
        (LIBRARY, "Resume scheduled defense"),
        ("/library", "Check pending defense"),
    ]:
        url = link(get(client, page), RESUME)
        assert attempt not in get(other, url)
        for _ in range(2):
            url = link(get(client, url), "Check older attempts")
            get(other, url, 404)
        found = link(get(client, url), label)
        assert found == attempt
        get(other, found, 404)
        if page == LIBRARY:
            play(client, found)
        else:
            assert "Verification queued" in get(client, found)
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    assert attempt not in get(client, url)
    assert count(db, "training_attempts") == 1


def reviewed_links(db, evidence, patch):
    from chess_coach import unified_defense_resume

    client = browser(db)
    other = browser(db, "other_learner")
    (first,) = scheduled(client, LIBRARY)
    older = post(client, START, first)
    resume = link(get(client, LIBRARY), RESUME)
    assert link(get(client, resume), "Resume scheduled defense") == older
    assert older not in get(other, resume)
    get(other, older, 404)

    obsolete = []
    for number, label in enumerate(("Resume scheduled defense", "Check pending defense"), 1):
        key = another(db, number)
        patch.setattr(Clock, "at", Clock.at + timedelta(seconds=1))
        (offer,) = [f for f in scheduled(client, LIBRARY) if f["key"] == key]
        url = post(client, START, offer)
        (move,) = forms(get(client, url), MOVE)
        if label == "Check pending defense":
            play(client, url)
        for path in (LIBRARY, resume):
            assert f'href="{url}">{label}</a>' in get(client, path)
        assert url in get(client, "/library")

        detail = f"/evidence/{key}"
        (review,) = forms(get(client, detail), detail + "/review")
        assert post(client, detail + "/review", review | {"decision": "accept"}) == detail
        post(client, MOVE, move | {"move": "a1b1"}, 400)
        get(client, url, 404)
        post(client, START, offer, 400)
        obsolete.append(url)
        for path in (link(get(client, LIBRARY), RESUME), "/library", LIBRARY):
            page = get(client, path)
            assert all(old not in page for old in obsolete)
            assert older in page
        (fresh,) = [f for f in scheduled(client, LIBRARY) if f["key"] == key]
        assert fresh["snapshot"] != offer["snapshot"]

    # Both newer rows are stale. Continue from the last raw row, even on an empty page.
    patch.setattr(unified_defense_resume, "PAGE", 2)
    page = get(client, link(get(client, "/library"), RESUME))
    assert "No unfinished defenses on this page" in page
    more = link(page, "Check older attempts")
    get(other, more, 404)
    assert link(get(client, more), "Resume scheduled defense") == older
    assert forms(get(client, older), MOVE)
    assert count(db, "objective_requests") == 1
    assert count(db, "training_attempts") == 0
    new = post(client, START, fresh)
    assert new not in obsolete and forms(get(client, new), MOVE)
    assert link(get(client, resume), "Resume scheduled defense") == new


def paged(db, evidence, patch):
    # Small pages put real same-position enrollments on three separate pages.
    patch.setattr(unified_defense_history, "PAGE", 2)
    client = browser(db)
    (first,) = scheduled(client, LIBRARY)
    one = grade(db, client, first)
    for number in range(1, 5):
        key = another(db, number)
        (offer,) = [f for f in scheduled(client, LIBRARY) if f["key"] == key]
        post(client, START, offer)
    patch.setattr(Clock, "at", Clock.at + timedelta(minutes=10))
    assert not scheduled(client) and not scheduled(client, LIBRARY)

    def check_for(path):
        (url,) = re.findall(
            r'href="([^"]+/check/' + str(evidence) + r'\?[^"]+)">' + MORE + "</a>",
            get(client, path),
        )
        return unescape(url)

    check = check_for(PLAN)
    assert all(check_for(path) == check for path in (LIBRARY, *PLANS))
    query_plans(db, check.split("cursor=")[1])
    get(browser(db, "other_learner"), check, 404)
    get(client, check + "0", 404)
    final = link(get(client, check), MORE)
    (offer,) = scheduled(client, final)
    assert offer["key"] == str(evidence)
    post(client, START, offer | {"defense_cursor": ""}, 400)
    post(client, START, offer | {"defense_cursor": offer["defense_cursor"] + "0"}, 400)
    two = interleave(db, client, patch, offer)
    get(client, final, 404)
    post(client, START, offer, 400)
    play(client, two)
    post(client, START, offer, 400)
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    older = link(get(client, two), "Find previous defense review")
    get(browser(db, "other_learner"), older, 404)
    older = link(get(client, older), "Find previous defense review")
    assert link(get(client, older), "Previous defense review") == one
    assert count(db, "training_attempts") == 2
    assert count(db, "unified_training_enrollments") == 6


def shared(db, evidence, patch):
    from chess_coach import curriculum_unified_owned, fork_detector
    from chess_coach.objective_fork_contract import MISS_VERSION
    from tests.fork_import_due import choice
    from tests.objective_fork_support import owned_fork

    client = browser(db)
    (first,) = scheduled(client, LIBRARY)
    grade(db, client, first)
    second = another(db, 2)
    patch.setattr(Clock, "at", Clock.at + timedelta(minutes=1))
    (later,) = scheduled(client, LIBRARY)
    assert later["key"] == second and first["snapshot"] != later["snapshot"]
    grade(db, client, later)
    assert count(db, "training_items") == 2
    assert (
        db.connection.execute("SELECT count(DISTINCT prompt_fen) FROM unified_sessions").fetchone()[
            0
        ]
        == 1
    )

    # Exercise a real execution card alongside both defenses.
    fixture, _ = owned_fork(":memory:", patch, "f6g5")
    pgn = fixture.connection.execute("SELECT pgn FROM games").fetchone()[0]
    fixture.close()
    execution = source(db, pgn, fork_detector)
    page = get(client, "/library?family=fork")
    assert len(forms(page, START)) == 2
    form = choice(page, "Practice and schedule this fork")
    practice = choice(page, "Practice this fork (no schedule change)")
    assert form["key"] == execution and form["version"] == MISS_VERSION
    assert practice["key"] == execution and practice["version"] == MISS_VERSION
    assert form["training"] == "1" and form["snapshot"]
    assert "training" not in practice and "snapshot" not in practice
    play(client, post(client, START, form), "b5d6")
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}

    patch.setattr(Clock, "at", Clock.at + timedelta(minutes=9))
    for path in PLANS:
        (due,) = scheduled(client, path)
        assert due["key"] == str(evidence)
    patch.setattr(Clock, "at", Clock.at + timedelta(minutes=1))
    assert len(scheduled(client, LIBRARY)) == 2
    for path in PLANS:
        (due,) = scheduled(client, path)
        assert due["key"] == str(evidence)
        (execute,) = [
            f
            for f in forms(get(client, path), START)
            if f.get("version") == MISS_VERSION and f.get("item_id")
        ]
        assert execute["key"] == execution
    post(client, START, due | {"item_id": execute["item_id"]}, 400)
    post(client, START, execute | {"item_id": due["item_id"]}, 400)

    # Isolate a canonical position collision without inventing a dual certificate.
    fen = db.connection.execute(
        "SELECT prompt_fen FROM unified_sessions WHERE source_version=? LIMIT 1", (VERSION,)
    ).fetchone()[0]
    real = curriculum_unified_owned.fork_candidate

    def collide(*args, **kwargs):
        task = real(*args, **kwargs)
        return {**task, "prompt_key": " ".join(fen.split()[:4])} if task else None

    with patch.context() as collision:
        collision.setattr(curriculum_unified_owned, "fork_candidate", collide)
        both = forms(get(client, PLAN), START)
        assert {f.get("item_id") for f in both if f.get("item_id")} == {
            due["item_id"],
            execute["item_id"],
        }
    opened = post(client, START, due)
    assert forms(get(client, opened), MOVE)
    (remaining,) = scheduled(client, PLAN)
    assert remaining["key"] == second
    assert count(db, "training_attempts") == 3


def competing_publication(db):
    from chess_coach.db import Database
    from chess_coach.objective_verify import compute

    # Let a second connection win between verification and publication.
    def verify(connection, request, clock, *, seconds):
        result = compute(connection, request, clock, seconds=seconds)
        other = Database(db.path)
        try:
            # Each worker owns its proof budget.
            assert Context().run(process, other, LEARNER)["outcomes"] == {"correct": 1}
        finally:
            other.close()
        return result

    assert process(db, LEARNER, verifier=verify)["outcomes"] == {"correct": 1}
    assert process(db, LEARNER)["processed"] == 0
    for table in ("objective_results", "training_attempts", "unified_training_completions"):
        assert count(db, table) == 1


def query_plans(db, cursor):
    from chess_coach.curriculum_due import due_page
    from chess_coach.unified_defense_resume import resume

    conn = db.connection
    first = conn.execute(
        """SELECT s.prompt_fen,e.item_id,e.attempt_id FROM unified_training_enrollments e
           JOIN unified_sessions s USING(attempt_id) ORDER BY e.rowid LIMIT 1"""
    ).fetchone()
    statements = []
    conn.set_trace_callback(statements.append)
    try:
        for marker in (None, cursor):
            unified_defense_history.find(
                db, first["prompt_fen"], first["item_id"], LEARNER, cursor=marker
            )
        resume(db, LEARNER, None)
        resume(db, LEARNER, first["attempt_id"])
        item = due_page(db, Clock.at, None, 5)[0]
        due_page(db, Clock.at, [item["due_order"], item["id"]], 5)
    finally:
        conn.set_trace_callback(None)
    plans = [
        row[3]
        for sql in statements
        if sql.startswith(("SELECT", "WITH"))
        for row in conn.execute("EXPLAIN QUERY PLAN " + sql)
    ]
    assert sum("SEARCH e USING INTEGER PRIMARY KEY (rowid>? AND rowid<?)" in p for p in plans) == 2
    assert sum("idx_curriculum_source_due" in p for p in plans) >= 3
    assert any("idx_recognition_unified_prompt" in p and "rowid<?" in p for p in plans)
    assert any("idx_unified_sessions_subject" in p and "attempt_id>?" in p for p in plans)
    assert any("idx_unified_sessions_subject" in p and "started_at<?" in p for p in plans)
    assert not any(p.startswith("SCAN unified_") for p in plans)
