"""Exercise accepted repeated headers through the CLI, explicit raw override and sync."""

from tests.fork_import_games import OTHER, SITE, Game


def _conflicts():
    # Hold the sync ID fixed for Link and Site. For repeated GameId the
    # importer itself takes the last ID, so check both possible source IDs.
    for tag in ("Link", "Site", "GameId"):
        game_id = "" if tag == "GameId" else "AbCd1235"
        values = ("AbCd1234", "AbCd1235") if not game_id else (SITE + "abcd/white", OTHER)
        for order, pair in (("first", values), ("last", values[::-1])):
            claims = tuple((tag, value) for value in pair)
            for route, identity in (("cli", ""), ("override", game_id), ("sync", game_id)):
                game = Game(
                    2,
                    "?",
                    sync=route == "sync",
                    override=route == "override",
                    game_id=identity,
                    claims=claims,
                )
                yield f"claims-{tag}-{order}-{route}", ([Game(1), game], ())


def cases():
    yield from _conflicts()
    # A different reply prevents exact replay from masking a lost ID.
    for label, tag, value in (
        ("site", "Site", SITE),
        ("player", "Site", SITE + "xyZ9/white"),
        ("link", "Link", SITE),
        ("override", "Site", SITE),
    ):
        claims = ((tag, value), (tag, "?"))
        game = Game(2, "?", moves="f6g5 e8f7", claims=claims, override=label == "override")
        yield f"claims-sole-{label}", ([Game(1), game], ())
    # The same overwrite must not disqualify a genuinely independent game,
    # even with identical moves and multiple copies of its only claim.
    claims = (("Link", OTHER), ("Link", OTHER), ("Link", "Local"))
    yield "claims-sole-distinct", ([Game(1), Game(2, "?", claims=claims)], (0, 1))
    # SQLite text substr stops at NUL even though ingestion and the PGN
    # parser see the second Link after the ignored comment.
    for label, comment in (("nul", "comment\x00"), ("clean", "comment")):
        claims = (("Link", OTHER), ("%", comment), ("Link", SITE + "abcd/white"))
        yield f"claims-comment-{label}", ([Game(1), Game(2, "?", claims=claims)], ())
    for port in ("bogus", "65536", ""):
        invalid = OTHER.replace(".org/", f".org:{port}/")
        yield f"claims-port-{port or 'empty'}", ([Game(1), Game(2, invalid)], ())
    # A valid last claim must not hide a malformed first one, or vice versa.
    for tag, bad, good in (
        ("Site", OTHER.replace(".org/", ".org:bad/"), OTHER),
        ("Link", SITE + "xy", OTHER),
        ("GameId", "short", "AbCd1235"),
    ):
        for index, pair in enumerate(((bad, good), (good, bad))):
            claims = ((tag, pair[0]), (tag, pair[1]))
            yield f"claims-invalid-{tag}-{index}", ([Game(1), Game(2, "?", claims=claims)], ())
    # A disputed record must neither count nor disqualify either clean game.
    disputed = Game(2, "?", claims=(("Link", SITE), ("Link", OTHER)))
    yield "claims-third", ([Game(1), disputed, Game(3, OTHER)], (0, 2))
    # Consistent repeats and a valid explicit port are positive evidence.
    player = OTHER.replace(".org/", ".org:443/") + "xyZ9/white"
    claims = (("Link", player), ("Link", OTHER), ("GameId", "AbCd1235"), ("GameId", "AbCd1235"))
    yield "claims-distinct", ([Game(1), Game(2, OTHER, sync=True, claims=claims)], (0, 1))
