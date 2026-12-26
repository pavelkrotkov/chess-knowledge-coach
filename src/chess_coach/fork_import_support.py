"""Count independent support inside a single bounded, verified sample."""

from collections import Counter, defaultdict

from .fork_import_identity import read
from .recurrence_collect import deduplicate

PAIR = ("fork", "execute")


def _origins(db, ids, check):
    origins = {}
    for game in ids:
        if check:
            check()
        try:
            origins[game] = read(db, game)
        except (TypeError, ValueError):
            continue
    return _attributed(origins)


def _attributed(origins):
    # An unattributed copy cannot add to a known game, or connect two different
    # provider games. Keep qualified IDs separate even with identical play.
    known = {o.replay for o in origins.values() if o.provider}
    return {g: o for g, o in origins.items() if o.provider or o.replay not in known}


def _components(origins, keys):
    # A same-time replay may also be a player link for another import.
    # Join both kinds of evidence before choosing any representatives.
    links = defaultdict(set)
    for game, origin in origins.items():
        links[("replay", keys[game])].add(game)
        if origin.provider:
            links[("provider", origin.provider)].add(game)
        elif origin.local_record:
            links[("local", origin.local_record)].add(game)
    groups = {game: {game} for game in origins}
    for linked in links.values():
        merged = set().union(*(groups[game] for game in linked))
        for game in merged:
            groups[game] = merged
    return groups


def _representatives(origins, items):
    keys = {item["game_id"]: item["game_key"] for item in items}
    groups = _components(origins, keys)
    periods = {item["game_id"]: item["period"] for item in items}
    observed = {i["game_id"]: i["decision"]["observation_at"] for i in items}
    for game, group in groups.items():
        # Conflicting dates on opposite sides of a boundary establish neither
        # period. Within one period prefer the synced record, then a stable key.
        if len({periods[g] for g in group}) == 1:
            yield game, min(group, key=lambda g: (not origins[g].synced, observed[g], keys[g], g))


def select(db, items, excluded, check=None):
    forks = [i for i in items if (i["skill"], i["operation"]) == PAIR]
    origins = _origins(db, {i["game_id"] for i in forks}, check)
    representatives = dict(_representatives(origins, forks))
    keys = {i["game_id"]: i["game_key"] for i in forks}
    result = []
    for item in items:
        if (item["skill"], item["operation"]) != PAIR:
            result.append(item)
        elif item["game_id"] in representatives:
            # Only this report groups by the representative's key. Every ply
            # retains its real game, position, evidence and decision for links.
            game = representatives[item["game_id"]]
            result.append({**item, "game_key": keys[game]})
        else:
            excluded["uncertain fork provenance"] += 1
    # Existing per-ply deduplication keeps the first eligible example.
    # Prefer the same actual source regardless of mapping or import order.
    return sorted(
        result, key=lambda i: i["game_id"] != representatives.get(i["game_id"], i["game_id"])
    )


def coaching(db, items, check, excluded):
    if not items or (items[0]["skill"], items[0]["operation"]) != PAIR:
        return items
    if excluded is None:
        excluded = Counter()
    return deduplicate(select(db, items, excluded, check), excluded)


def require_independent(db, lesson, bindings):
    if (lesson["skill"], lesson["operation"]) != PAIR:
        return
    keys = {
        item["game_id"]: source["game_key"]
        for item, source in zip(lesson["examples"], bindings, strict=True)
    }
    origins = _origins(db, keys, None)
    groups = _components(origins, keys)
    if len(groups) != len(bindings) or any(len(group) != 1 for group in groups.values()):
        raise ValueError("independent fork games unavailable")
