"""Prepare independently bound skewer-prevention results for both branches."""

from .opening_public_fork_later import branches
from .opening_public_skewer_prevention_branch import branch


def evaluate(index, identity, start, deadline):
    binding = {**identity, "index_sha256": identity["policy"]["skewer_prevention"]["index_sha256"]}
    result, sample = branches(index, binding, deadline, brancher=branch)
    return result, sample, None
