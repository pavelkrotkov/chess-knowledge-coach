"""Validate plan form values and a checked capture advisory."""

from .plan_page_focus import generation as current_generation


def minutes(value):
    if value in (None, ""):
        return None
    if not value.isascii() or not value.isdigit():
        raise ValueError("invalid practice window")
    return int(value)


def validate_advisory(db, result):
    if result.get("capture_status") != "history_unavailable" or not result.get("capture_focus"):
        return
    version = current_generation(db)
    if version is None or version != result.get("capture_generation"):
        result["capture_focus"] = None
