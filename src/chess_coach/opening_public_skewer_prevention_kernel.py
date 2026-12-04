"""Independently verify the exact existing named-prevention certificate."""

from dataclasses import asdict

from .opening_public_skewer_prevention_budget import Incomplete
from .skewer_prevention import assess, verify


def qualify(request, budget):
    budget.call()
    result = assess(request, deadline=budget.deadline)
    if result.reason == "deadline":
        raise Incomplete("deadline")
    if result.status != "supported" or result.certificate is None:
        budget.unresolved += 1
        return None
    budget.call()
    checked = verify(request, result.certificate, deadline=budget.deadline)
    if checked.status != "supported":
        budget.unresolved += 1
        raise Incomplete("independent verification unavailable")
    budget.check()
    return asdict(result.certificate)
