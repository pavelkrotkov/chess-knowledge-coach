"""Project a checked worked-example reference without exposing proof bodies."""


def _example(value, target, kind, branch):
    part = value.get("branches", {}).get(branch, {})
    if kind == "fork":
        part = part.get("forks", {})
    elif kind == "pin_prevention":
        part = part.get("origins", {}).get(target.get("origin"), {})
    elif kind == "prevention":
        subtype = target.get("subtype") or ""
        origin = subtype.removeprefix("knight_fork_")
        part = part.get("origins", {}).get(origin, {})
    example = part.get("example")
    return example if isinstance(example, dict) else None


def reference(value, target, kind, branch):
    example = _example(value, target, kind, branch)
    if example is None:
        return None
    source, record, ply = example.get("source"), example.get("record_hash"), example.get("ply")
    if not isinstance(source, str) or not isinstance(record, str) or type(ply) is not int:
        return None
    return {
        "source": source,
        "record_sha256": record,
        "ply": ply,
        "history_sha256": example.get("history_sha256"),
        "full_history_sha256": example.get("full_history_sha256"),
    }
