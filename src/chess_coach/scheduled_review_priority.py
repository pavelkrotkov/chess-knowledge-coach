"""Offer repeated exercises from the current session window, before any proof."""

from collections import defaultdict

from .fact_fingerprint import canonical, digest
from .learner_identity import normalize_identity
from .mastery_time import parse_utc
from .objective_fork_contract import GOAL as FORK
from .objective_fork_defense_contract import GOAL as DEFENSE
from .objective_promotion_contract import FORCE, NOW
from .public_mate_contract import OBJECTIVE as PUBLIC_MATE
from .scheduled_review_sources import LABELS
from .unified_corpus_mate import OBJECTIVE as CORPUS_MATE

# Display only. The verified family still comes from the rebound training item.
FAMILIES = {
    FORK: "fork",
    DEFENSE: "fork",
    NOW: "promotion",
    FORCE: "promotion",
    "capture_named_target": "hanging_piece",
    PUBLIC_MATE: "mate_in_one",
    CORPUS_MATE: "mate_in_one",
}


def _label(row):
    skill = FAMILIES.get(row["objective"])
    side = row["learner_color"]
    start = parse_utc(row["started_at"])
    if skill and side in ("white", "black") and start:
        return f"{LABELS[skill]} as {side.title()} · started {start:%Y-%m-%d %H:%M:%S} UTC"
    return None


def _candidate(row, subject, owner):
    attempt = row["attempt_id"]
    return (
        (row["subject"], row["owner"]) == (subject, owner)
        and isinstance(attempt, str)
        and 0 < len(attempt) <= 256
        and row["receipt"] == attempt
        and isinstance(row["item_id"], int)
        and isinstance(row["training_attempt_id"], int)
    )


def _choices(points, subject, sessions):
    groups = defaultdict(list)
    owner = normalize_identity(subject)
    for row in sessions:
        points.check()
        if _candidate(row, subject, owner):
            groups[row["item_id"]].append(row)

    if len(groups) < 2:
        return {}  # No competing exercise can take priority.

    choices = {}
    for item, group in groups.items():
        if len(group) < 2 or not (label := _label(group[0])):
            continue
        # Rebuild the key from the exact owner's visible reviews. An old
        # selection cannot silently switch cards as the window moves.
        key = digest(canonical([subject, item, [row["attempt_id"] for row in group]]))
        choices[key] = (item, label)
    return choices


def prioritize(points, subject, sessions, requested):
    choices = _choices(points, subject, sessions)
    key = requested[0] if len(requested) == 1 else None
    selected = key if key in choices else None
    if selected:
        item, _ = choices[selected]
        # Stable within each partition. No session or scheduler entry is
        # removed, and the key is never used for a lookup or a receipt link.
        sessions = sorted(sessions, key=lambda row: row["item_id"] != item)
    labels = {key: label for key, (_, label) in choices.items()}
    return sessions, labels, selected
