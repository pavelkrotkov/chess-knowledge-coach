"""Guard the private repeat example with real sessions, grades and game scans."""

from datetime import UTC, datetime, timedelta

from chess_coach import fork_game_trend_scan, unified_fork_worker
from chess_coach.evidence_review import review_evidence
from chess_coach.ingest import ingest_pgn
from chess_coach.objective_fork_contract import MISS_VERSION
from chess_coach.objective_worker import process
from chess_coach.training import review_item
from chess_coach.unified_session_events import reveal, submit
from chess_coach.unified_sessions import start
from chess_coach.web import create_app
from tests import objective_fork_support
from tests.objective_fork_support import SUBJECT, owned_fork

BASE = "https://coach.invalid"
START = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
URL = "/plan/forks/progress"
GAME = "One opportunity in a different game"


def _page(path, root, subject=SUBJECT):
    app = create_app(
        db_path=path,
        subject=subject,
        actor="fixture",
        corpus="progress",
        login="fixture",
        origin=BASE,
        project_root=root,
    )
    client = app.test_client()
    assert client.get(URL, base_url=BASE).status_code == 403
    response = client.get(URL, base_url=BASE, headers={"Tailscale-User-Login": "fixture"})
    assert response.status_code == 200
    return response.get_data(as_text=True)


def _practice(db, evidence, patch, case, root, *, origin=START):
    def now():
        return (origin + timedelta(seconds=seconds)).isoformat()

    for module in (
        "unified_sessions",
        "unified_training_enroll",
        "unified_session_apply",
        "objective_request",
        "objective_publication",
        "unified_capture_completion",
    ):
        patch.setattr(f"chess_coach.{module}.now", now)
    source = dict(
        subject=SUBJECT,
        source_type="own-game",
        version=MISS_VERSION,
        key=str(evidence),
        training=True,
    )
    seconds = 0
    start(db, attempt_id="owned-first", **source)
    seconds = 1
    if case == "help":
        reveal(db, "owned-first", SUBJECT, event_id="help")
    submit(db, "owned-first", SUBJECT, event_id="answer", move="b5c7" if case == "help" else "e7d6")

    def open_repeat():
        nonlocal seconds
        seconds = {"early": 3, "micro_early": 60.999999}.get(case, 61)
        start(db, attempt_id="owned-repeat", **source)

    finish = unified_fork_worker.finish_objective

    def settle(*args):
        nonlocal seconds
        if case in {"pending", "tie"}:
            open_repeat()
            seconds = 61 if case == "tie" else 61.25
        finish(*args)

    with patch.context() as worker:
        worker.setattr(unified_fork_worker, "finish_objective", settle)
        seconds = 61 if case == "settled_tie" else 2
        if case == "late":
            open_repeat()
            seconds = 61.25
        assert process(db, SUBJECT)["processed"] == 1
    if case == "intervening":
        card = db.connection.execute("SELECT item_id FROM training_attempts").fetchone()[0]
        review_item(db, card, "again", reviewed_at=START + timedelta(seconds=10))
    if case not in {"pending", "tie", "late"}:
        open_repeat()
    seconds = 62
    if case == "imprecise":
        seconds = 120
        patch.setattr("chess_coach.unified_session_apply.now", lambda: "2025-01-01T12:02+00:00")
    if case == "fraction":
        seconds += 0.123456
    submit(db, "owned-repeat", SUBJECT, event_id="answer", move="b5d6")
    seconds += 1
    assert process(db, SUBJECT)["outcomes"] == {"correct": 1}
    if case == "help":
        # The retry after help is the first grade. Only a third attempt
        # can complete a pair, using the retry's actual saved due time.
        assert "Same position" not in _page(db.path, root)
        seconds = 662
        start(db, attempt_id="after-retry", **source)
        seconds += 1
        submit(db, "after-retry", SUBJECT, event_id="answer", move="b5d6")
        seconds += 1
        assert process(db, SUBJECT)["outcomes"] == {"correct": 1}


def game(time, opponent, tag=""):
    return f'''[Event "Synthetic"]
[White "{SUBJECT}"]
[Black "{opponent}"]
{tag}[UTCDate "2025.01.01"]
[UTCTime "{time}"]
[SetUp "1"]
[FEN "b3k3/4B3/5K1p/1N3b2/8/8/8/8 w - - 0 2"]
[Result "1-0"]

2. Nc7+ 1-0
'''


def _games(db, path, root, patch):
    def scanned(pgn):
        assert ingest_pgn(db, pgn)["games"] == 1
        fork_game_trend_scan.run(db, SUBJECT, root)
        return _page(path, root)

    # A tie, an earlier game, missing seconds, a cross-route provider copy,
    # then the exact original replay with a new date and no provider tag.
    for time in ("12:01:02", "12:01:01", "12:02"):
        assert GAME not in scanned(game(time, time))
    assert GAME not in scanned(game("12:01:03", "copy", '[Site "https://lichess.org/abcd1234"]\n'))
    raw = db.connection.execute("SELECT pgn FROM games WHERE id=1").fetchone()[0]
    replay = raw.replace(
        '[GameId "abcd1234"]', '[UTCDate "2025.01.01"]\n[UTCTime "12:01:04"]'
    ).replace("*", "1-0")
    assert GAME not in scanned(replay)
    page = scanned(game("12:01:05", "different"))
    position = db.connection.execute("SELECT max(id) FROM positions").fetchone()[0]
    assert GAME in page and f'/decisions/{position}"' in page
    assert (
        "Played a proved fork" in page and "1 proved opportunity in 1 checked learner turn" in page
    )
    assert "12:01:05+00:00" in page and "miss rate" not in page
    assert "No matched group" in page
    from chess_coach import fork_progress_game
    from chess_coach.tactical_course_budget import PreviewUnavailable

    def unavailable(*args):
        raise PreviewUnavailable()

    with patch.context() as slow:
        slow.setattr(fork_progress_game, "later", unavailable)
        partial = _page(path, root)
        assert GAME not in partial and "reviewed when due" in partial

    # A retained summary with no checked root cannot support a decision link.
    from chess_coach.fork_game_trend_paths import binding, location
    from chess_coach.fork_game_trend_validate import validate
    from chess_coach.short_mate_trend_store import read, write

    cache = location(db, root)
    state = read(cache, binding(db, SUBJECT), validator=validate)
    detail = state["games"][0].pop("root_details")
    write(cache, state)
    partial = _page(path, root)
    assert GAME not in partial and "reviewed when due" in partial
    state["games"][0]["root_details"] = detail
    write(cache, state)

    # Even a plausible rematch is inconclusive for this example.
    assert GAME not in scanned(game("12:01:06", "different"))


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
        with monkeypatch.context() as patch:

            def imported(db, raw, case=case):
                if case == "fraction":
                    # The exact source itself qualifies in the scan after the answer.
                    raw = '[UTCDate "2025.01.01"]\n[UTCTime "12:01:08"]\n' + raw.replace("*", "1-0")
                return ingest_pgn(db, '[GameId "abcd1234"]\n' + raw)

            patch.setattr(objective_fork_support, "ingest_pgn", imported)
            db, evidence = owned_fork(path, patch, "f6g5")
            try:
                _practice(db, evidence, patch, case, root)
                if case == "fraction":
                    fork_game_trend_scan.run(db, SUBJECT, root)
                version = db.connection.execute("PRAGMA data_version").fetchone()[0]
                page = _page(path, root)
                assert db.connection.execute("PRAGMA data_version").fetchone()[0] == version
                assert ("reviewed when due" in page) == (case in {"due", "fraction", "help"}), case
                assert ("Same position" in page) == (
                    case in {"due", "early", "fraction", "help"}
                ), case
                assert ("owned-first" in page) == (case not in {"help", "intervening", "imprecise"})
                if case == "help":
                    assert "2 of 2 successful" in page and "/unified/after-retry" in page
                if case == "fraction":
                    assert "12:01:02.123456+00:00" in page
                    assert "1 proved opportunity" in page and GAME not in page
                if case != "due":
                    continue
                assert "1 of 2 successful" in page and '/decisions/1"' in page
                assert "/unified/owned-first" in page and "/unified/owned-repeat" in page
                assert "12:00:01+00:00" in page and "12:01:02+00:00" in page
                assert "Verified incorrect" in page and "Verified correct" in page
                assert "owned-first" not in _page(path, root, "other")
                _games(db, path, root, patch)
                review_evidence(db, evidence, decision="reject", actor="fixture")
                assert "owned-first" not in _page(path, root)
            finally:
                db.close()
