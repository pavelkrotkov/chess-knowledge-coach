"""One private, owner-bound request for a locally prepared course."""

import re
import secrets

from .deep_selection_source import learner_key
from .opening_queue_files import read
from .opening_queue_location import location
from .opening_queue_lock import lock
from .opening_queue_write import write
from .tactical_course_choice import BACKRANK_SELECTION, normalize, request_selection
from .tactical_course_offer import PREPARE_SLOT, SLOT
from .tactical_course_request_status import status as status

VERSION = "tactical-course-request-v1"
SELECTED_VERSION = "tactical-course-request-v2"
BACKRANK_VERSION = "tactical-course-request-v3"


def _selection_valid(item):
    try:
        version = item.get("version")
        fixed = {VERSION: None, BACKRANK_VERSION: BACKRANK_SELECTION}
        if version in fixed:
            return item.get("selection") == fixed[version]
        return version == SELECTED_VERSION and (
            normalize(item.get("selection")) == item.get("selection")
        )
    except (ValueError, TypeError):
        return False


def valid(item, database, learner, corpus):
    if not isinstance(item, dict):
        return False
    request_id = item.get("id")
    identity = (item.get("version"), item.get("database"), item.get("owner"), item.get("corpus"))
    return (
        _selection_valid(item)
        and identity == (item["version"], database, learner_key(learner), corpus)
        and item.get("state") in {"queued", "running", "complete", "unavailable"}
        and isinstance(request_id, str)
        and re.fullmatch(r"[0-9a-f]{32}", request_id) is not None
    )


def enqueue(db, root, learner, corpus, *, selected=None):
    """Coalesce pending requests; never replace an unrecognized private slot."""
    if not isinstance(corpus, str) or not corpus:
        raise ValueError("course corpus unavailable")
    # A repeated request is coalesced only when its exact selection matches.
    chosen = None if selected is None else request_selection(selected)
    directory, database = location(db, root, learner)
    with lock(directory):
        slot = directory / PREPARE_SLOT
        old = read(slot)
        if _coalesced(slot, old, directory, database, learner, corpus, chosen):
            return
        # Keep legacy requests recognizable and give selected requests their own
        # version so retries preserve the chosen weaknesses exactly.
        item = {
            "version": VERSION,
            "database": database,
            "owner": learner_key(learner),
            "corpus": corpus,
            "state": "queued",
            "id": secrets.token_hex(16),
        }
        if chosen is not None:
            item["version"] = BACKRANK_VERSION if chosen == BACKRANK_SELECTION else SELECTED_VERSION
            item["selection"] = chosen
        write(slot, item)


def _coalesced(slot, old, directory, database, learner, corpus, chosen):
    # Never replace an unrecognized slot, or coalesce a different selection.
    if not slot.exists() and not slot.is_symlink():
        return False
    if not valid(old, database, learner, corpus):
        raise ValueError("course request unavailable")
    if old["state"] in {"queued", "running"} and (
        "offer" not in old or read(directory / SLOT) == old.get("previous_offer")
    ):
        if old.get("selection") != chosen:
            raise ValueError("another course selection is pending")
        return True
    return False
