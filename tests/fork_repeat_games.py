"""Compare scan coverage and replay identity against the same saved pair."""

from chess_coach import fork_game_trend_scan
from chess_coach.ingest import ingest_pgn
from tests.fork_repeat_report import GAME, _page
from tests.objective_fork_support import SUBJECT


def check_games(db, path, root, patch):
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
    _proved(db, page)
    _partial(db, path, root, patch)

    # Even a plausible rematch is inconclusive for this example.
    assert GAME not in scanned(game("12:01:06", "different"))


def _partial(db, path, root, patch):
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


def _proved(db, page):
    position = db.connection.execute("SELECT max(id) FROM positions").fetchone()[0]
    assert GAME in page and f'/decisions/{position}"' in page
    assert (
        "Played a proved fork" in page and "1 proved opportunity in 1 checked learner turn" in page
    )
    assert "12:01:05+00:00" in page and "miss rate" not in page
    assert "No matched group" in page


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
