"""Determine whether a checked public family sample is complete."""

from .opening_branch_target_prevention_coverage import prevention
from .opening_fork_nomination_coverage import coverage as fork_coverage


def complete(value, target, kind, window, label):
    part = value.get("branches", {}).get(label, {})
    if kind == "fork":
        forks = part.get("forks", {})
        proof = {
            "fork_window": window,
            "sample": value.get("sample"),
            "fork_sample": value.get("fork_sample"),
        }
        return fork_coverage(proof, part, forks)["coverage_complete"]
    sample = value.get("sample")
    if not isinstance(sample, dict) or sample.get("truncated") is not False:
        return False
    if kind == "prevention":
        return prevention(part, target)
    if target.get("origin"):
        part = part.get("origins", {}).get(target["origin"], {})
    return _standard(part)


def _standard(part):
    selected = part.get("selected")
    if type(selected) is not int or selected <= 0:
        return False
    incomplete = part.get("preparation_incomplete", part.get("incomplete"))
    counts = (incomplete, part.get("unsupported"), part.get("censored"))
    conditions = (
        part.get("status") == "prepared",
        part.get("analyzed") == selected,
        all(type(count) is int and count == 0 for count in counts),
        part.get("more_eligible") is False,
        part.get("unknown_context") == 0,
        part.get("interrupted", False) is False,
    )
    return all(conditions)
