"""Preserved PGN pairs for the authenticated missed-fork report."""


def signatures(game_id, link):
    # Exercise each first-line field as both the saved source and later game.
    site = link.replace("Link", "Site")
    for count in (0, 1, 2, 7):
        marks = "\ufeff" * count
        for field, tag, other in (
            ("link", link, game_id),
            ("site", site, game_id),
            ("id", game_id, link),
        ):
            yield f"{count}-{field}", (marks + tag, "local"), (other, "local"), False

        # A bare source has no header to carry the shared alias. A second,
        # conflicting ID must not become the only visible ID after parsing.
        marked = marks + link
        yield f"{count}-bare", ("", "K8qR2aTx"), (marked, "local"), False
        conflict = marked + '\n[GameId "Z9tP3qYv"]'
        yield f"{count}-conflict", (game_id, "local"), (conflict, "local"), False
        distinct = marked.replace("K8q", "k8q")
        yield f"{count}-distinct", (game_id, "local"), (distinct, "local"), True


def providers(live, other):
    short = '[Site "https://lichess.org/12345678"]'
    player = short.replace("78", "789011")
    bare = '[GameId "12345678"]'
    unrelated = '[GameId "Z9tP3qYv"]'
    mixed = player + "\n" + live
    yield "numeric-site", (short, "local"), (mixed, "local"), False
    yield "numeric-id", (bare, "local"), (mixed, "local"), False
    yield "numeric-player", (short, "local"), (player, "local"), False

    # Even an unrelated game cannot disambiguate inconsistent providers.
    # Swap which tag names each provider, including a shorter equal ID.
    for name, link in (("equal", live), ("unequal", other)):
        swapped = link.replace("Link", "Site") + "\n" + player.replace("Site", "Link")
        claims = player + "\n" + link
        yield name, (unrelated, "local"), (claims, "local"), False
        yield f"{name}-swap", (short, "local"), (swapped, "local"), False
    same = short + "\n" + live.replace("789011", "78")
    yield "equal-short", (unrelated, "local"), (same, "local"), False

    # Two explicit Chess.com URLs can differ only in their final digit.
    duplicate = live + "\n" + live.replace("Link", "Site")
    yield "full-live", (duplicate, "local"), (other, "local"), True
    opaque = '[Link "https://example.invalid/game/opaque"]'
    yield "opaque-copy", (opaque, "local"), (opaque, "local"), False
    yield "opaque-distinct", (opaque, "local"), (opaque.replace("opaque", "other"), "local"), True
