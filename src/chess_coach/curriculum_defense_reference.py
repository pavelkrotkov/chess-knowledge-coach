"""Revalidate an exact fork-prevention card before including it in a plan."""

import json

import chess

from .objective_fork_defense_contract import GOAL, is_source
from .objective_fork_defense_source import resolve
from .unified_defense_schedule import card, outstanding
from .unified_session_state import session_row
from .unified_source_current import snapshot_hash


def _matches(db, owner, key, fingerprint, source, item_id):
    item = card(db, owner, key, fingerprint)
    return (
        item is not None
        and item["id"] == item_id
        and snapshot_hash(source) == fingerprint
        and source["objective"] == GOAL
    )


def candidate(db, row, ref, *, check=None):
    owner = json.loads(row["source_ref"])[0]
    if check:
        check()
    try:
        version, key, fingerprint = ref
        source = resolve(db, version, key, owner)
        if not _matches(db, owner, key, fingerprint, source, row["id"]):
            return False, None
        fen = source["prompt_fen"]
        if "due" in dict(row):
            active, more = outstanding(db, fen, row["id"], owner)
            if active:
                return True, {
                    "defense_check": {
                        "key": key,
                        "attempt": active["attempt_id"],
                        "snapshot": fingerprint,
                    }
                }
            if more:
                return True, {"defense_check": {"key": key, "cursor": more}}
    except (TypeError, ValueError, KeyError, IndexError):
        return False, None
    if check:
        check()
    return True, {
        "source_type": "own-game",
        "source_version": version,
        "source_key": key,
        "prompt_fen": fen,
        "prompt_key": "prevent:" + " ".join(chess.Board(fen).fen(en_passant="fen").split()[:4]),
        "skill": "fork",
        "operation": "prevent",
        "objective": "Prevent the anchored knight fork.",
        "unified_training": True,
    }


def _navigation(db, subject, entry):
    if "cursor" in entry:
        return entry
    # The scheduler folds names. The guarded attempt route requires the
    # original spelling. Bind the exact session to the already resolved card.
    try:
        row = session_row(db, entry["attempt"], subject)
    except ValueError:
        return None
    if (
        is_source(row)
        and row["source_key"] == entry["key"]
        and row["snapshot_hash"] == entry["snapshot"]
    ):
        return {"attempt": row["attempt_id"], "pending": row["status"] != "active"}
    return None


def navigation(db, page, subject):
    # Only the page gets navigation. Neither selection nor continuation
    # state should carry attempt IDs or spend a slot on an open card.
    scan = page["scan"]
    if entries := scan.get("defense_checks"):
        scan["defense_checks"] = [
            link for entry in entries if (link := _navigation(db, subject, entry))
        ]
    return page
