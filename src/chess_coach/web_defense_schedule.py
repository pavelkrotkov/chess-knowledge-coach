"""Offer a new review, an exact resume link or the saved due date."""

from .objective_fork_defense_contract import VERSION
from .objective_fork_defense_list import candidates
from .objective_fork_defense_source import resolve
from .unified_defense_schedule import card, due, outstanding
from .unified_source_current import snapshot_hash


def library(db, subject):
    page = candidates(db, subject)
    if not db.compat32:
        for item in page["candidates"]:
            try:
                item.update(_offer(db, subject, item["key"]))
            except (ValueError, KeyError, TypeError, IndexError):
                continue
    return page


def _offer(db, subject, key):
    source = resolve(db, VERSION, key, subject)
    fingerprint = snapshot_hash(source)
    item = card(db, subject, key, fingerprint)
    if not item:
        return {"snapshot": fingerprint}
    active = outstanding(db, source["prompt_fen"], item["id"], subject)
    if active:
        return {
            "attempt": active["attempt_id"] if active["subject"] == subject else None,
            "pending": active["status"] != "active",
        }
    if not due(item):
        return {"due": item["due"]}
    return {"snapshot": fingerprint, "item_id": item["id"]}
