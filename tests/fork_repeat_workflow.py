"""Guard the private repeat example with real sessions, grades and game scans."""

from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta

from chess_coach import fork_game_trend_scan
from chess_coach.evidence_review import review_evidence
from chess_coach.ingest import ingest_pgn
from chess_coach.objective_worker import process
from chess_coach.unified_session_events import submit
from chess_coach.unified_sessions import start
from tests import objective_fork_support
from tests.fork_defense_schedule import Clock
from tests.fork_repeat_games import check_games
from tests.fork_repeat_games import game as game
from tests.fork_repeat_practice import first_answer, repeat
from tests.fork_repeat_report import GAME as GAME
from tests.fork_repeat_report import _page, _render, outcome
from tests.objective_fork_support import SUBJECT, owned_fork

START = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)


@contextmanager
def case_patch(monkeypatch, case):
    with monkeypatch.context() as patch:
        try:
            yield patch
        except Exception as error:
            error.add_note(f"Fork repeat history {case}")
            raise


def _practice(db, evidence, patch, case, root, *, origin=START):
    source = first_answer(db, evidence, patch, origin, assisted=case == "help")
    repeat(db, source, patch, case, origin)
    if case == "help":
        # The retry after help is the first grade. Only a third attempt
        # can complete a pair, using the retry's actual saved due time.
        assert "Same position" not in _page(db.path, root)
        Clock.at = origin + timedelta(seconds=662)
        start(db, attempt_id="after-retry", **source)
        Clock.at += timedelta(seconds=1)
        submit(db, "after-retry", SUBJECT, event_id="answer", move="b5d6")
        Clock.at += timedelta(seconds=1)
        assert process(db, SUBJECT)["outcomes"] == {"correct": 1}


def workflow(tmp_path, monkeypatch):
    for case in (
        "due",
        "early",
        "late",
        "pending",
        "tie",
        "help",
        "intervening",
        "imprecise",
        "fraction",
    ):
        root = tmp_path / case
        data = root / ".runtime" / "data"
        data.mkdir(parents=True)
        path = data / "practice.sqlite"
        with case_patch(monkeypatch, case) as patch:

            def imported(db, raw, case=case):
                if case == "fraction":
                    # The exact source itself qualifies in the scan after the answer.
                    raw = '[UTCDate "2025.01.01"]\n[UTCTime "12:01:08"]\n' + raw.replace("*", "1-0")
                return ingest_pgn(db, '[GameId "abcd1234"]\n' + raw)

            patch.setattr(objective_fork_support, "ingest_pgn", imported)
            db, evidence = owned_fork(path, patch, "f6g5")
            with closing(db):
                _practice(db, evidence, patch, case, root)
                if case == "fraction":
                    fork_game_trend_scan.run(db, SUBJECT, root)
                page = _render(db, root)
                assert ("reviewed when due" in page) == (case in {"due", "fraction", "help"}), case
                outcome(page, case)
                if case == "due":
                    _due(db, evidence, path, root, page, patch)


def _due(db, evidence, path, root, page, patch):
    # Verify the same source and both practice links before invalidating
    # the reviewed evidence that makes this pair eligible.
    assert "1 of 2 successful" in page and '/decisions/1"' in page
    assert "/unified/owned-first" in page and "/unified/owned-repeat" in page
    assert "12:00:01+00:00" in page and "12:01:02+00:00" in page
    assert "Verified incorrect" in page and "Verified correct" in page
    assert "owned-first" not in _page(path, root, "other")
    check_games(db, path, root, patch)
    review_evidence(db, evidence, decision="reject", actor="fixture")
    assert "owned-first" not in _page(path, root)
