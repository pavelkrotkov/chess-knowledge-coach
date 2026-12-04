"""Merge per-game evidence without duplicating its context."""

from .opening_public_mate_coverage import record


def merge(result, item):
    if result["example"] is None and item["example"] is not None:
        key = item["example"]
        result["contexts"][key] = item["contexts"][key]
    if result["single"] is None and item["single"] is not None:
        key = item["single"]
        result["single"] = key
        result["contexts"][key] = item["contexts"][key]
    record(result, item)
    for name, value in item["categories"].items():
        if name not in result["categories"]:
            result["categories"][name] = value
            key = value["context"]
            result["contexts"][key] = item["contexts"][key]
    result["positions_examined"] += item["positions_examined"]
    result["positions_unvisited"] += item["positions_unvisited"]
