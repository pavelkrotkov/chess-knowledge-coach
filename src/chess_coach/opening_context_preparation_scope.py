"""Require the same verified evaluation and history policies before comparison."""


def comparison(left, right):
    fields = (
        "depth",
        "engine_sha256",
        "requested_nodes",
        "requested_seconds",
        "source_index_sha256",
    )
    if any(key not in left or key not in right or left[key] != right[key] for key in fields):
        return False
    return all(left[key] is not None for key in ("depth", "engine_sha256", "source_index_sha256"))


def _checked(value):
    return value["status"] == "checked" and value["history"]["status"] == "checked"


def history(left, right):
    if not _checked(left) or not _checked(right):
        return False
    if left["history"] != right["history"] or not left["history"].get("sample_binding"):
        return False
    if any(
        left.get(key) != right.get(key)
        for key in ("limits", "source_index_sha256", "source_filter")
    ):
        return False
    return all(
        left["selection"].get(key) == right["selection"].get(key)
        for key in ("color", "parent", "path")
    )
