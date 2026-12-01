"""Validate part delivery entries against their derived parent chapter identities."""

from .fact_fingerprint import digest


def _entry(key, entry, binding, chapters):
    if not isinstance(key, str) or not key.isdecimal() or str(int(key)) != key:
        return False
    index = int(key)
    if index >= len(binding["indices"]) or not isinstance(entry, dict):
        return False
    return (entry.get("parent_sha256"), entry.get("original_index"), entry.get("chapter_hash")) == (
        binding["parent_sha256"],
        binding["indices"][index],
        digest(chapters[index]["pgn"]),
    )


def matches(state, target):
    binding = target["multipart"]
    delivery = state.get("tactical_delivery")
    if not isinstance(delivery, dict) or delivery.get("multipart") != binding:
        return False
    entries = delivery.get("chapters")
    if not isinstance(entries, dict):
        return False
    return all(
        _entry(key, entry, binding, target["course"]["chapters"]) for key, entry in entries.items()
    )
