"""Summarize checked examples without copying proof trees or private histories."""

from .opening_integrated_example_indices import indexed
from .opening_integrated_example_item import item


def example(value):
    if not isinstance(value, dict):
        return None
    result = item(value, 0)
    observer = value.get("observer")
    if isinstance(observer, dict):
        result["observer"] = {
            name: observer[name]
            for name in ("version", "status", "reason", "origin", "outcome")
            if name in observer
        }
    return result


def examples(branch):
    if not isinstance(branch, dict):
        return []
    records = branch.get("records")
    if isinstance(records, list):
        return indexed(records, branch.get("examples"), example)
    values = branch.get("examples")
    if not isinstance(values, list):
        values = [branch.get("example")]
    return [summary for item in values if (summary := example(item)) is not None]


def observations(branch):
    if not isinstance(branch, dict) or not isinstance(branch.get("records"), list):
        return []
    return [summary for item in branch["records"] if (summary := example(item)) is not None]
