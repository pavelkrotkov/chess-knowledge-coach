"""Project a checked family into two separately sourced compact branch rows."""

from .opening_integrated_branch import branch_row


def _policy(value, kind):
    policy = value["binding"]["policy"]
    details = policy.get(kind, {}) if kind != "capture" else policy
    if not isinstance(details, dict):
        return {}
    result = dict(details)
    for name in ("proof_seconds", "shared_seconds"):
        if name in policy:
            result[name] = policy[name]
    return result


def _sample(value):
    if not isinstance(value, dict):
        return None
    return {
        key: item
        for key, item in value.items()
        if item is None or isinstance(item, (bool, int, float, str))
    }


def family(kind, window, value):
    result = {
        "family": kind,
        "window": window,
        "owned_alignment": {
            "status": "unmapped",
            "reason": "choice opportunity and source context have not been shown equivalent",
        },
    }
    if value is None:
        return {
            **result,
            "status": "unavailable",
            "reason": "missing_or_unverified",
            "played": {"status": "unavailable"},
            "candidate": {"status": "unavailable"},
        }
    branches = value["branches"]
    return {
        **result,
        "status": "prepared",
        "version": value["version"],
        "policy": _policy(value, kind),
        "sample": _sample(value.get("sample")),
        "played": branch_row(branches.get("played"), kind, "played"),
        "candidate": branch_row(branches.get("alternative"), kind, "alternative"),
    }
