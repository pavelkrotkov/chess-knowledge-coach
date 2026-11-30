"""One private, owner-bound request for a locally prepared course."""

import re
import secrets

from .deep_selection_source import learner_key
from .opening_queue_files import read
from .opening_queue_location import location
from .opening_queue_lock import lock
from .opening_queue_write import write
from .tactical_course_choice import request_selection
from .tactical_course_offer import PREPARE_SLOT, SLOT
from .tactical_course_request_contract import (
    BACKRANK_VERSION as BACKRANK_VERSION,
)
from .tactical_course_request_contract import (
    DEFAULT_BACKRANK_VERSION as DEFAULT_BACKRANK_VERSION,
)
from .tactical_course_request_contract import (
    MIXED_BACKRANK_VERSION as MIXED_BACKRANK_VERSION,
)
from .tactical_course_request_contract import (
    SELECTED_VERSION as SELECTED_VERSION,
)
from .tactical_course_request_contract import (
    VERSION as VERSION,
)
from .tactical_course_request_contract import (
    _selection_valid,
    request_version,
)
from .tactical_course_request_status import status as status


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
    version = request_version(chosen)
    directory, database = location(db, root, learner)
    with lock(directory):
        slot = directory / PREPARE_SLOT
        old = read(slot)
        if _coalesced(slot, old, directory, database, learner, corpus, chosen, version):
            return
        # Keep legacy requests recognizable and give selected requests their own
        # version so retries preserve the chosen weaknesses exactly.
        item = {
            "version": version,
            "database": database,
            "owner": learner_key(learner),
            "corpus": corpus,
            "state": "queued",
            "id": secrets.token_hex(16),
        }
        if chosen is not None:
            item["selection"] = chosen
        write(slot, item)


def _coalesced(slot, old, directory, database, learner, corpus, chosen, version):
    # Never replace an unrecognized slot, or coalesce a different selection.
    if not slot.exists() and not slot.is_symlink():
        return False
    if not valid(old, database, learner, corpus):
        from .tactical_course_rollover import preparation

        preparation(directory, old, database, learner, corpus)
        return False
    if old["state"] in {"queued", "running"} and (
        "offer" not in old or read(directory / SLOT) == old.get("previous_offer")
    ):
        if (old.get("selection"), old["version"]) != (chosen, version):
            raise ValueError("another course selection is pending")
        return True
    return False
