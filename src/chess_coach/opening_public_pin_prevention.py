"""Prepare each public pin-prevention origin without starving either branch."""

import sqlite3
import time
from functools import partial

from .opening_public_fork_later import branches
from .opening_public_mate_coverage import unavailable
from .opening_public_pin_prevent_branch import branch, combined
from .opening_public_prevention_observe import ProofLimit


def evaluate(index, identity, start, deadline):
    budget = {"branch": 0, "total": 0}
    policy = identity["policy"]["pin_prevention"]

    def check():
        if time.monotonic() >= deadline:
            raise TimeoutError("public pin prevention deadline")

    def charge():
        check()
        if (
            budget["branch"] >= policy["created_pin_proofs_per_branch"]
            or budget["total"] >= policy["created_pin_proofs_per_preparation"]
        ):
            raise ProofLimit()
        budget["branch"] += 1
        budget["total"] += 1

    binding = {**identity, "index_sha256": policy["index_sha256"]}
    handler = partial(
        branch, origin="existing", start=start, budget=budget, check=check, charge=charge
    )
    existing, sample = branches(index, binding, deadline, brancher=handler)
    created = {label: unavailable("deadline") for label in ("played", "alternative")}
    if time.monotonic() < deadline:
        handler = partial(
            branch, origin="created", start=start, budget=budget, check=check, charge=charge
        )
        try:
            created, current = branches(index, binding, deadline, brancher=handler)
            if current != sample:
                raise ValueError("public pin source changed")
        except (TimeoutError, sqlite3.OperationalError):
            if time.monotonic() < deadline:
                raise
    return combined(existing, created, budget["total"]), sample, None
