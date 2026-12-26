"""Each synthetic game pair has its own scan, practice grades and private page."""

from contextlib import closing
from itertools import chain

from chess_coach import fork_game_trend_scan
from chess_coach.ingest import ingest_pgn
from tests import objective_fork_support
from tests.fork_repeat_checks import _render
from tests.fork_repeat_headers import providers, signatures
from tests.fork_repeat_records import Lichess, records
from tests.fork_repeat_workflow import GAME, _practice, game
from tests.objective_fork_support import SUBJECT, owned_fork

SHORT = '[GameId "abcd1234"]'
PLAYER = '[GameId "abcd1234ABCD"]'
SITE = '[Site "https://lichess.org/abcd1234"]'
EMBED = '[Site "https://lichess.org/embed/abcd1234"]'
LINK = '[Link "https://lichess.org/embed/abcd1234ABCD?theme=brown"]'


def _import(db, raw, tag, source, *, preserve):
    # The source fixture already has a placeholder Site. Replace it to
    # avoid exercising the repeated-header veto instead of the URL check.
    if "[Site " in tag:
        raw = raw.replace('[Site "?"]\n', "")
    raw = tag + "\n" + raw if tag else raw
    if isinstance(source, Lichess):
        return source.ingest(db, raw)
    result = ingest_pgn(db, raw, source=source, raw_pgn_override=raw if preserve else None)
    if preserve:
        stored = db.connection.execute("SELECT pgn FROM games ORDER BY id DESC LIMIT 1").fetchone()
        assert stored[0] == raw
    return result


ALIASES = [
    ((PLAYER, "local"), (EMBED, "local"), False),
    ((SHORT, "local"), (LINK, "local"), False),
    ((LINK, "local"), (SHORT, "local"), False),
    ((EMBED, "local"), (PLAYER, "local"), False),
    ((PLAYER, "local"), ("", "abcd1234"), False),
    (("", "abcd1234ABCD"), (SITE, "local"), False),
    ((SITE, "local"), ("", "abcd1234ABCD"), False),
    (("", "abcd1234"), (PLAYER, "local"), False),
    ((SHORT, "local"), ('[Link "https://lichess.org/unknown/abcd1234"]', "local"), False),
    (
        (SHORT, "local"),
        ('[Link "https://lichess.org/embed/abcd1234/other123"]', "local"),
        False,
    ),
    ((SHORT, "local"), (EMBED.replace(".org/", ".org:443/"), "local"), False),
    ((SHORT, "local"), (SITE.replace("1234", "1234/black#5"), "local"), False),
    ((SHORT, "local"), (PLAYER.replace("abcd", "efgh"), "lichess"), True),
    (
        ('[GameId "1234567890"]', "local"),
        ('[Link "https://www.chess.com/game/live/1234567890"]', "local"),
        False,
    ),
    ((SHORT, "local"), (LINK.replace("abcd", "Abcd"), "local"), True),
    ((SHORT, "chesscom"), ('[Site "https://lichess.org/other123"]', "chesscom"), True),
    ((SHORT, "local"), ("", "other123"), True),
    (
        (
            '[Site "Chess.com"]\n[Link "https://www.chess.com/game/live/1234567890"]',
            "chess.com",
        ),
        (
            '[Site "Chess.com"]\n[Link "https://www.chess.com/game/live/1234567891"]',
            "chess.com",
        ),
        True,
    ),
]

ID = '[GameId "K8qR2aTx"]'
BLUE = '[Link "https://lichess.org/embed/K8qR2aTxwXs9?theme=blue"]'
MARKED = "\ufeff" + BLUE
LIVE = '[Link "https://www.chess.com/game/live/123456789011"]'
OTHER = LIVE.replace("9011", "9012")

# Preserve the exact first line, including the controls without a signature.
PRESERVED = {
    "marked-link": ((ID, "local"), (MARKED, "local"), False),
    "source-link": ((MARKED, "local"), (ID, "local"), False),
    "marked-id": ((BLUE, "local"), ("\ufeff" + ID, "local"), False),
    "source-id": (("\ufeff" + ID, "local"), (BLUE, "local"), False),
    "marked-site": ((ID, "local"), (MARKED.replace("Link", "Site"), "local"), False),
    "bare-source": (("", "K8qR2aTx"), (MARKED, "local"), False),
    "bare-later": ((MARKED, "local"), ("", "K8qR2aTx"), False),
    "conflict": ((ID, "local"), (MARKED + '\n[GameId "Z9tP3qYv"]', "local"), False),
    "unmarked": ((ID, "local"), (BLUE, "local"), False),
    "distinct": ((ID, "local"), (MARKED.replace("K8q", "k8q"), "local"), True),
    "analysis": ((ID, "local"), ('[Link "https://lichess.org/analysis"]', "local"), False),
    "live": ((LIVE, "local"), (OTHER, "local"), True),
    "live-with-id": ((LIVE + '\n[GameId "123456789011"]', "local"), (OTHER, "local"), True),
    "live-bare": ((LIVE, "local"), ("", "123456789011"), False),
    "bare-suffix": (("", "123456789011"), ("", "123456789012"), False),
}


def aliases(tmp_path, monkeypatch):
    for index, pair in enumerate(ALIASES):
        _case(tmp_path, monkeypatch, f"alias-{index}", pair, preserve=False)
    for name, pair in PRESERVED.items():
        _case(tmp_path, monkeypatch, name, pair, preserve=True)

    # Reuse the original preserved cases wherever they already test this order.
    for name, left, right, distinct in chain(
        signatures(ID, BLUE), providers(LIVE, OTHER), records(LIVE, OTHER)
    ):
        for order, pair in (("first", (left, right, distinct)), ("last", (right, left, distinct))):
            if pair not in PRESERVED.values():
                _case(tmp_path, monkeypatch, f"{name}-{order}", pair, preserve=True)


def _case(tmp_path, monkeypatch, name, pair, *, preserve):
    with monkeypatch.context() as patch:
        try:
            _report(tmp_path / name, patch, *pair, preserve=preserve)
        except Exception as exc:
            exc.add_note(f"Report identity {name} {pair!r}")
            raise


def _report(tmp_path, monkeypatch, first, second, distinct, *, preserve):
    def imported(db, raw):
        return _import(db, raw, *first, preserve=preserve)

    data = tmp_path / ".runtime" / "data"
    data.mkdir(parents=True)
    monkeypatch.setattr(objective_fork_support, "ingest_pgn", imported)
    db, evidence = owned_fork(data / "pair.sqlite", monkeypatch, "f6g5")
    with closing(db):
        _practice(db, evidence, monkeypatch, "due", tmp_path)
        assert _import(db, game("12:01:03", "later"), *second, preserve=preserve)["games"] == 1
        fork_game_trend_scan.run(db, SUBJECT, tmp_path)
        page = _render(db, tmp_path)
        assert "reviewed when due" in page
        assert "/unified/owned-first" in page and "/unified/owned-repeat" in page
        assert "Verified incorrect" in page and "Verified correct" in page
        # Provider conflicts suppress only the later decision. Both grades
        # still refer to the same verified original position.
        assert '/decisions/1"' in page
        assert (GAME in page) == distinct
        assert ('/decisions/3"' in page) == distinct
