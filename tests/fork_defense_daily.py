"""Daily keeps a guarded return path beside the next new puzzle."""

from datetime import timedelta
from typing import cast

from chess_coach import web_views
from chess_coach.curriculum_window_cursor import decode
from chess_coach.evidence_review import review_evidence
from chess_coach.ingest import ingest_pgn
from chess_coach.objective_worker import process
from chess_coach.tactical_opportunities import record_game_opportunities
from tests.fork_defense_history import grade, link
from tests.fork_defense_schedule import (
    LEARNER,
    LIBRARY,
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
from tests.test_web import FEN

TIMED = "/plan?goal=balanced&minutes=5"
PLANS = ("/plan", TIMED, PLAN)
PUZZLE = "/practice/start"


def _mate(db):
    # Give the same owner a fresh, eligible puzzle alongside the due card.
    # The observation predates the frozen defense clock in both archives.
    db.connection.execute(
        "INSERT INTO puzzle_corpora(version,source,checksum) VALUES('fixture','fixture','hash')"
    )
    db.connection.execute(
        """INSERT INTO puzzles(puzzle_id,corpus_id,fen,source,solution,rating,
        rating_deviation,themes_json,objective)
        VALUES ('first-mate',1,?,'','g8h8 c5f8',1200,80,'[]','execute')""",
        (FEN,),
    )
    db.connection.commit()
    raw = f'''[White "{LEARNER}"]
[Black "Opponent"]
[UTCDate "2026.12.11"]
[UTCTime "12:00:00"]
[SetUp "1"]
[FEN "8/8/8/8/4Q3/2K5/8/2k5 w - - 0 1"]

1. Qd3# *
'''
    assert ingest_pgn(db, raw)["games"] == 1
    observations = record_game_opportunities(db, count(db, "games"), learner=LEARNER)
    evidence = cast(list[int], observations[0]["evidence_ids"])[0]
    review_evidence(db, evidence, decision="accept", actor="fixture")


def _open(db, patch, plan):
    # Match the GET fixture clock during the default puzzle POST recheck.
    # Otherwise wall time can make the next defense review due again.
    patch.setattr("chess_coach.web_recommendation.daily_plan", web_views.daily_plan)
    client = browser(db)
    (first,) = scheduled(client, LIBRARY)
    previous = grade(db, client, first)
    patch.setattr(Clock, "at", Clock.at + timedelta(minutes=10))
    page = get(client, plan)
    assert page.index(START) < page.index(PUZZLE)
    assert not forms(get(client, "/plan?limit=1"), PUZZLE)
    (repeat,) = forms(page, START)
    url = post(client, START, repeat)
    assert url != previous
    post(client, START, repeat, 400)
    return client, url


def _check_plan(db, client, url, label, plan):
    # The resume link must not become a second start form or a signed offer.
    page = get(client, plan)
    assert link(page, label) == url
    assert not forms(page, START)
    (mate,) = forms(page, PUZZLE)
    assert mate["puzzle_id"] == "first-mate"
    if mate["cursor"]:
        assert url.split("/")[-1] not in str(decode(db, mate["cursor"]))
    assert link(get(client, plan), label) == url


def _resume(db, client, url, label):
    before = db.connection.serialize()
    for plan in PLANS:
        _check_plan(db, client, url, label, plan)
    assert link(get(client, LIBRARY), label) == url
    assert db.connection.serialize() == before
    assert count(db, "unified_training_enrollments") == 2
    assert count(db, "training_items") == 1


def _return_then_new(db, patch, plan):
    _mate(db)
    client, url = _open(db, patch, plan)
    _resume(db, client, url, "Resume scheduled defense")
    play(client, url)
    _resume(db, client, url, "Check pending defense")
    assert process(db, LEARNER)["outcomes"] == {"correct": 1}
    assert count(db, "unified_training_completions") == 2
    page = get(client, plan)
    assert url not in page and not forms(page, START)
    (mate,) = forms(page, PUZZLE)
    assert mate["puzzle_id"] == "first-mate"
    get(client, post(client, PUZZLE, mate))


def _private_and_current(db, evidence, decision):
    # The normalized card owner is shared by both spellings, but only
    # the exact session owner can follow the guarded route.
    client = browser(db, LEARNER.upper())
    (offer,) = scheduled(client, LIBRARY)
    url = post(client, START, offer)
    assert link(get(client, "/plan"), "Resume scheduled defense") == url
    for subject in (LEARNER, "another"):
        other = browser(db, subject)
        assert url not in get(other, "/plan")
        get(other, url, 404)
    review_evidence(db, evidence, decision=decision, actor="fixture")
    assert url not in get(client, "/plan")
    get(client, url, 404)


# Each entry runs in the atomic workflow's own fixture and clock context.
def daily_default(db, evidence, patch):
    _return_then_new(db, patch, "/plan")


def daily_timed(db, evidence, patch):
    _return_then_new(db, patch, TIMED)


def daily_superseded(db, evidence, patch):
    _private_and_current(db, evidence, "accept")


def daily_rejected(db, evidence, patch):
    _private_and_current(db, evidence, "reject")
