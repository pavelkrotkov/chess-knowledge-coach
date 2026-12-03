"""Keep owned descriptive choice evidence separate from public observations."""


def _slots(value):
    return [
        {key: slot[key] for key in ("kind", "status", "source_state") if key in slot}
        for slot in value
        if isinstance(slot, dict)
    ]


def _protection(value):
    keys = ("state", "overlap", "allocations", "history_used", "proof_used", "proof_limit")
    return {key: value[key] for key in keys if key in value}


def _schedule(value):
    if not isinstance(value, dict):
        return None
    names = ("state", "cycle", "coverage", "pending", "protection_pending")
    result = {key: value[key] for key in names if key in value}
    if isinstance(value.get("slots"), list):
        result["slots"] = _slots(value["slots"])
    if isinstance(value.get("protection"), dict):
        result["protection"] = _protection(value["protection"])
    return result


def owned(projection):
    value = projection.value
    if value is None:
        return {"status": "unavailable", "reason": "missing_or_unverified"}
    report = value["profile"]
    names = (
        "dimensions",
        "outcome_context",
        "coverage",
        "selection_counts",
        "checking_coverage",
        "protection_coverage",
        "purpose_coverage",
    )
    return {
        "status": "prepared",
        "version": value["version"],
        "source_binding": projection.key,
        "prepared_at": value["prepared_at"],
        "scope": value["scope"],
        "limits": value["limits"],
        "purpose_schedule": _schedule(report.get("purpose_schedule")),
        **{key: report[key] for key in names},
    }
