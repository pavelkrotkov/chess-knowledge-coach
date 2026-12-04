"""Bind one context request to its bounded input sources."""

import time

from .learner_identity import normalize_identity
from .opening_public_proof_index import index_hash
from .opening_queue_budget import BrowserBudget
from .opening_unfamiliar_guard import start
from .opening_unfamiliar_sources import catalog_dataset

SECONDS = 25


def initialize(db, root, learner, budget, deadline, preference):
    if preference not in (None, "less_new_material"):
        raise ValueError("opening preference unavailable")
    if budget is None:
        budget = BrowserBudget(db)
    if budget.db is not db:
        raise ValueError("opening budget belongs to another connection")
    budget.expires = min(budget.expires, time.monotonic() + SECONDS)
    if deadline is not None:
        budget.expires = min(budget.expires, deadline)
    subject = normalize_identity(learner)
    if subject is None:
        raise ValueError("learner unavailable")
    db.connection.create_function(
        "normalized_opening_owner", 1, normalize_identity, deterministic=True
    )
    try:
        binding = start(db, root, subject)
    except (OSError, ValueError):
        return None
    checksum = index_hash(binding[1], budget.expires)
    with budget.scope(snapshot=True):
        dataset = catalog_dataset(db)
    return subject, budget, binding, checksum, dataset
