"""Require complete game scans before linking a later decision."""

from chess_coach import fork_game_trend_scan
from chess_coach.fork_game_trend_paths import binding, location
from chess_coach.fork_game_trend_validate import validate
from chess_coach.ingest import ingest_pgn
from chess_coach.short_mate_trend_store import read, write
from tests.fork_repeat_games import game
from tests.fork_repeat_report import GAME, _render
from tests.objective_fork_support import SUBJECT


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

    # Force only the second learner turn to reach its real deadline. The
    # proved first turn cannot by itself establish full game coverage.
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

    _rescan(db, root, cache, key)


def _rescan(db, root, cache, key):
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
