"""Select only positively evidenced target experiments at a declared priority."""


def _priority(item):
    value = item.get("priority")
    if value is None:
        return 0
    if type(value) is not int or value < 0:
        raise ValueError("target priority unavailable")
    return value


def _positive(targets):
    return [
        index
        for index, item in enumerate(targets)
        if item["status"] in {"supported", "provisional"}
    ]


def _blocked(targets, best):
    return any(item["status"] == "unknown" and _priority(item) < best for item in targets)


def choose(targets):
    positive = _positive(targets)
    if not positive:
        return {"status": "unknown", "targets": targets}
    best = min(_priority(targets[index]) for index in positive)
    if _blocked(targets, best):
        return {"status": "unknown", "reason": "higher_priority_unavailable", "targets": targets}
    selected = [index for index in positive if _priority(targets[index]) == best]
    status = (
        "supported"
        if all(targets[index]["status"] == "supported" for index in selected)
        else "provisional"
    )
    return {"status": status, "targets": targets, "selected_indices": selected}
