"""Validate and confirm a selected style projection or checked absence."""

from .style_projection_confirm import confirmed
from .style_projection_size import check as check_size


def _value(value, render, deadline, watch, expected_version):
    if value is None:
        if watch is None or any(item is not None for item in watch.slots.values()):
            return None, False
        return object(), True
    if value.get("version") != expected_version:
        return None, False
    check_size(value)
    return (render(value, deadline) if render is not None else value), False


def selected_result(
    db,
    engines,
    binding,
    budget,
    generation,
    identity,
    value,
    render,
    deadline,
    watch,
    observe,
    expected_version,
):
    result, absent = _value(value, render, deadline, watch, expected_version)
    if result is None:
        return None
    current = (
        confirmed(db, engines, binding, budget, generation, identity, result)
        if watch is None
        else confirmed(db, engines, binding, budget, generation, identity, result, watch=watch)
    )
    if current is not None and watch is not None:
        watch.check(budget.check)
        if observe is not None:
            observe(watch)
    return None if absent else current
