"""Exercise repeat-report boundaries with independent, synthetic saved grades."""

import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from chess_coach import fork_game_trend_scan, unified_capture_completion
from chess_coach.fork_game_trend_paths import binding, location
from chess_coach.fork_game_trend_validate import validate
from chess_coach.fork_repeat_grade import instant
from chess_coach.ingest import ingest_pgn
from chess_coach.short_mate_trend_store import read, write
from tests import objective_fork_support
from tests.fork_repeat_reads import fixed_pair
from tests.fork_repeat_workflow import GAME, START, _page, _practice, game
from tests.objective_fork_support import SUBJECT, owned_fork

ORIGIN = START.replace(microsecond=123456)
DUE = "2025-01-01T12:01:01.123456+00:00"


@contextmanager
def _pair(root, patch, case="due"):
    def imported(db, raw):
        return ingest_pgn(db, '[GameId "abcd1234ABCD"]\n' + raw)

    data = root / ".runtime" / "data"
    data.mkdir(parents=True)
    patch.setattr(objective_fork_support, "ingest_pgn", imported)
    db, evidence = owned_fork(data / "pair.sqlite", patch, "f6g5")
    try:
        _practice(db, evidence, patch, case, root, origin=ORIGIN)
        yield db
    finally:
        db.close()


def _render(db, root):
    conn = db.connection
    before = conn.execute("PRAGMA data_version").fetchone()[0], conn.total_changes
    page = _page(db.path, root)
    assert before == (conn.execute("PRAGMA data_version").fetchone()[0], conn.total_changes)
    return page


def _saved_time(root, patch, case, replacement=None):
    saved = []

    def serialize(record, **kwargs):
        if "due" in record and not saved:
            saved.append(record["due"])
            if replacement:
                record = dict(record, due=replacement)
        return json.dumps(record, **kwargs)

    with patch.context() as clock:
        clock.setattr(unified_capture_completion, "json", SimpleNamespace(dumps=serialize))
        with _pair(root / case, clock, case) as db:
            assert saved == [DUE]
            page = _render(db, root / case)
            assert ("reviewed when due" in page) == (case in {"due", "offset"})
            if case == "early":
                assert "Same position" not in page
            else:
                assert "/unified/owned-first" in page and "/unified/owned-repeat" in page
            if case == "micro_early":
                assert "started before the saved review time" in page
            if case in {"pending", "tie", "settled_tie", "late"}:
                assert "review timing is uncertain" in page and GAME not in page


def _chronology(root, patch):
    for case in ("due", "micro_early", "pending", "tie", "settled_tie", "late"):
        _saved_time(root, patch, case)
    _saved_time(root, patch, "offset", "2025-01-01T06:31:01.123456-05:30")
    # The answer is late but the repeat started 58 seconds early. Alter only
    # the serialized receipt. A permissive parser would normalize this to +3s.
    _saved_time(root, patch, "early", "2025-01-01T13:00:03.123456+00:60")
    assert instant(DUE) == instant("2025-01-01T17:46:01.123456+05:45")
    for zone in ("+00:60", "-01:99", "+24:00", "-99:00"):
        with pytest.raises(ValueError):
            instant(DUE[:-6] + zone)


def _aliases(db, root):
    for index, (source, tag) in enumerate(
        (
            ("local", '[Site "https://lichess.org/abcd1234ABCD"]'),
            ("local", '[Link "https://lichess.org/game/export/abcd1234/black#3"]'),
            ("local", '[GameId "abcd1234"]'),
            ("lichess", '[GameId "abcd1234ZZZZ"]'),
            ("local", '[GameId "https://lichess.org/abcd1234#1"]'),
            ("https://lichess.org/abcd1234", ""),
            ("local", '[GameId "new12345"]\n[Link "https://lichess.org/other123"]'),
        )
    ):
        raw = game(f"12:01:0{index + 3}", f"alias-{index}", tag + "\n" if tag else "")
        assert ingest_pgn(db, raw, source=source)["games"] == 1
        fork_game_trend_scan.run(db, SUBJECT, root)
        page = _render(db, root)
        assert GAME not in page and "reviewed when due" in page


def _coverage(db, root, patch):
    classify = fork_game_trend_scan.classify

    def expire(board, played, deadline, clock, **kwargs):
        if played == "c7a8":
            return classify(board, played, deadline, lambda: deadline, **kwargs)
        return classify(board, played, deadline, clock, **kwargs)

    raw = game("12:01:03", "different").replace("Nc7+ 1-0", "Nc7+ Kd7 3. Nxa8 1-0")
    assert ingest_pgn(db, raw)["games"] == 1
    with patch.context() as scan:
        scan.setattr(fork_game_trend_scan, "classify", expire)
        fork_game_trend_scan.run(db, SUBJECT, root)
    cache = location(db, root)
    key = binding(db, SUBJECT)
    state = read(cache, key, validator=validate)
    assert state["games"][0]["results"] == [[3, "played", None], [5, "unknown", "turn_deadline"]]
    page = _render(db, root)
    assert GAME not in page and "reviewed when due" in page
    assert "2 of 2 learner turns attempted, 1 fully checked" in page

    # A new scan resolves the second turn with no qualifying candidates.
    cache.unlink()
    fork_game_trend_scan.run(db, SUBJECT, root)
    state = read(cache, key, validator=validate)
    turn = state["games"][0]["root_details"]["turns"][1]
    assert turn["outcome"] == "no_candidate" and turn["roots"]
    page = _render(db, root)
    assert GAME in page and "1 proved opportunity in 2 checked learner turns" in page
    turn["roots"].pop()
    write(cache, state)
    assert read(cache, key, validator=validate)
    page = _render(db, root)
    assert GAME not in page and "reviewed when due" in page
    assert "2 of 2 learner turns attempted, 1 fully checked" in page


def _empty_roots(db, root):
    raw = game("12:01:04", "empty").replace(
        "Nc7+ 1-0", "Nc7+ Kd7 3. Nxa8 Ke8 4. Nc7+ Kd7 5. Ne8 Kxe8 6. Bf8 1-0"
    )
    assert ingest_pgn(db, raw)["games"] == 1
    # The worker checks at most four turns per game per cycle.
    for _ in range(2):
        fork_game_trend_scan.run(db, SUBJECT, root)
    state = read(location(db, root), binding(db, SUBJECT), validator=validate)
    last = state["games"][0]["root_details"]["turns"][-1]
    assert last["outcome"] == "no_candidate" and last["total"] == 0
    page = _render(db, root)
    assert GAME in page and "1 proved opportunity in 5 checked learner turns" in page


def regressions(tmp_path, monkeypatch):
    _chronology(tmp_path / "times", monkeypatch)
    root = tmp_path / "coverage"
    with monkeypatch.context() as patch, _pair(root, patch) as db:
        _coverage(db, root, patch)
        _empty_roots(db, root)
    root = tmp_path / "aliases"
    with monkeypatch.context() as patch, _pair(root, patch) as db:
        _aliases(db, root)
        fixed_pair(db)
