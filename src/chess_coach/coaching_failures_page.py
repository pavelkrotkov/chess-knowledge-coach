"""Recheck the failure sources in one bounded skill page."""

from datetime import UTC, datetime

from .lesson_mechanisms import describe
from .lesson_source import source
from .mastery_time import source_cutoff
from .recurrence_selection import consider


def collect_page(
    db, learner, history, rows, groups, excluded, seen, *, check=lambda: None, as_of=None
):
    cache, parts = {}, {}
    previous = datetime(1, 1, 1, tzinfo=UTC)
    begin = datetime(2, 1, 1, tzinfo=UTC)
    finish = source_cutoff(as_of)
    for row in rows:
        check()
        item = consider(
            db, learner, row, {}, cache, parts, excluded, begin, finish, previous, _history=history
        )
        check()
        if item is None:
            continue
        # Retain each fork import until ranking sees all its provider links.
        # Still inspect a repeated mapping of the same physical ply only once.
        pair = (item["skill"], item["operation"])
        game = item["game_id"] if pair == ("fork", "execute") else item["game_key"]
        identity = (game, item["ply"], *pair, item["family"])
        if identity in seen:
            excluded["duplicate decision"] += 1
            continue
        inspected = source(
            db,
            learner,
            {"id": item["id"], "position_id": item["position_id"]},
            _history=history,
            check=check,
        )
        check()
        example = describe(inspected) if inspected else None
        if not example or not example["lines"]:
            excluded["lesson or legal line unavailable"] += 1
            continue
        seen.add(identity)
        key = (item["skill"], item["operation"], item["family"], item["version"])
        groups[key].append(item)
