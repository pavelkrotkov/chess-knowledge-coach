"""Keep compact objective outcomes tied to one checked public source decision."""

from .opening_integrated_forcing_rows import row


def context(item):
    if not isinstance(item, dict) or not isinstance(item.get("matrix"), dict):
        return None
    matrix = item["matrix"]
    composed = item.get("composed")
    return {
        "source": item.get("source"),
        "record": item.get("record"),
        "ply": item.get("ply"),
        "source_identity": item.get("source_identity"),
        "history_hash": item.get("history_hash"),
        "origin": composed.get("origin") if isinstance(composed, dict) else None,
        "target": matrix.get("target"),
        "selected": matrix.get("selected"),
        "unvisited": matrix.get("unvisited"),
        "interrupted": matrix.get("interrupted"),
        "rows": [row(item) for item in matrix.get("rows", []) if isinstance(item, dict)],
        "weight": "one source game and decision; categories can overlap",
    }
