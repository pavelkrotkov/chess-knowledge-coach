"""Bounded schedule lookup for a due candidate."""

from typing import TypeGuard

from .curriculum_due_window import eligible_again
from .curriculum_schedule import due_schedule_page
from .db import Database
from .objective_fork_defense_contract import VERSION as DEFENSE_VERSION


def check_schedule(db: Database, state: dict, candidate: dict, scan: dict) -> str | None:
    # Defense cards have independent schedules. Exact due and outstanding
    # checks already ran. Deduplicate only actionable defenses in due order.
    if (
        candidate.get("source_type") == "own-game"
        and candidate.get("source_version") == DEFENSE_VERSION
    ):
        state["scheduled_best"] = candidate["item_id"]
        return None
    budget = state["scan_limit"] - scan["scheduled_examined"]
    best, after, more, count, unavailable = due_schedule_page(
        db,
        candidate["prompt_key"],
        state["scheduled_after"],
        budget,
        state["scheduled_best"],
        state["subject_hash"],
    )
    scan["scheduled_examined"] += count
    state["scheduled_best"], state["scheduled_after"] = best, after
    if unavailable is not None:
        scan["scheduled_unavailable"] = True
        scan["scheduled_unavailable_item_id"] = unavailable
        return "scheduled_prompt_unavailable"
    if more:
        scan["scheduled_incomplete"] = True
        return "scheduled_scan_incomplete"
    return None


def eligible(candidate: dict | None, seen: set[str], window=None) -> TypeGuard[dict]:
    return candidate is not None and (
        candidate["prompt_key"] not in seen or eligible_again(candidate, seen, window)
    )
