"""Select and encode one checked private opening context result."""

import json
import time

from .opening_context_inventory import confirm, inventory
from .opening_queue_files import MAX_BYTES
from .tactical_course_budget import PreviewUnavailable


def select(db, root, learner, deadline, choice, teaching, preference):
    if choice is not None and preference is not None:
        raise ValueError("opening preference unavailable for this selection")
    state = {}
    if choice is not None:
        from .opening_unfamiliar_course import preview

        value, context = preview(
            db,
            root,
            learner,
            choice=choice,
            teaching=teaching,
            deadline=deadline,
            with_context=True,
        )
        state = context["_source_state"]
    else:
        value = inventory(
            db, root, learner, preference=preference, deadline=deadline, request_state=state
        )
    return value, state


def encode(db, root, learner, deadline, identity, generation, choice, value, state):
    text = json.dumps(value, indent=2, allow_nan=False)
    if len(text.encode()) + 1 > MAX_BYTES:
        raise ValueError("opening context output exceeds limit")
    if state and (choice is not None or value.get("status") == "prepared"):
        confirm(db, root, learner, state, identity, generation)
    elif time.monotonic() >= deadline:
        raise PreviewUnavailable("opening context deadline reached")
    return text
