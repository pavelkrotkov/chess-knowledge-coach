"""Use the Lichess transaction path for both the original and the later game."""

from typing import NamedTuple

from chess_coach import lichess_import


class Lichess(NamedTuple):
    record: str

    def ingest(self, db, raw):
        # The original owned fixture is unfinished. Complete both its Result
        # header and movetext so the real importer will accept it.
        raw = raw.replace("*", "1-0")
        with db.connection:
            db.connection.execute("BEGIN IMMEDIATE")
            result = lichess_import.import_records(db, [raw])
        row = db.connection.execute(
            "SELECT source, source_id, pgn FROM games ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert result["games"] == 1 and result["unsupported"] == 0
        assert tuple(row) == ("lichess", self.record, raw)
        return result


def records(live, other):
    short = "12345678"
    full = short + "9011"
    site = '[Site "https://lichess.org/12345678"]'
    bare = '[GameId "12345678"]'
    game = f'[GameId "{full}"]'
    unrelated = ('[GameId "K8qR2aTx"]', "local")
    mixed = game + "\n" + live
    yield "record-site", (site, "local"), (mixed, Lichess(full)), False
    yield "record-bare", (bare, "local"), (mixed, Lichess(full)), False
    same = bare + "\n" + live.replace(full, short)
    yield "record-short", unrelated, (same, Lichess(short)), False
    swapped = live.replace("Link", "Site") + "\n" + game
    yield "record-swapped", unrelated, ("\ufeff" * 7 + swapped, Lichess(full)), False
    unequal = game + "\n" + other
    yield "record-unequal", unrelated, (unequal, Lichess(full)), False
    player = site.replace(short, full)
    yield "fallback-mixed", unrelated, (player + "\n" + live, Lichess(full)), False
    yield "fallback-alias", (bare, "local"), (player, Lichess(full)), False
    yield "fallback-distinct", unrelated, ("\ufeff" * 2 + site, Lichess(short)), True
    yield (
        "record-suffix",
        (game, "local"),
        (game.replace("9011", "9012"), Lichess(short + "9012")),
        False,
    )
    yield "record-distinct", unrelated, (game, Lichess(full)), True

    # A URL in GameId is stored verbatim, even when it names another provider.
    chess_url = live.split('"')[1]
    lichess_url = player.split('"')[1]
    for name, url, distinct in (("chess", chess_url, False), ("lichess", lichess_url, True)):
        yield f"record-url-{name}", unrelated, (f'[GameId "{url}"]', Lichess(url)), distinct
    yield "url-alias", (site, "local"), (f'[GameId "{lichess_url}"]', Lichess(lichess_url)), False
    opaque = "fixture:opaque"
    opaque_id = f'[GameId "{opaque}"]'
    yield "opaque-record", unrelated, (opaque_id, Lichess(opaque)), True
    yield "opaque-mixed", unrelated, (opaque_id + "\n" + live, Lichess(opaque)), False

    # A generic import label does not bind a digest or its bare duplicate
    # GameId to a provider. Full Chess.com IDs must survive suffix comparison.
    yield "generic-links", (mixed, "chesscom"), (other, "chesscom"), True
    yield "generic-site", (mixed, "local"), (other, "local"), True
