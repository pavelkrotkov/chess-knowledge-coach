"""Validate the immutable versions of prepared-course requests."""

from .tactical_course_choice import BACKRANK_SELECTION, mixed_pairs, normalize

VERSION = "tactical-course-request-v1"
SELECTED_VERSION = "tactical-course-request-v2"
BACKRANK_VERSION = "tactical-course-request-v3"
DEFAULT_BACKRANK_VERSION = "tactical-course-request-v4"
MIXED_BACKRANK_VERSION = "tactical-course-request-v5"


def _selection_valid(item):
    try:
        version = item.get("version")
        fixed = {
            VERSION: None,
            BACKRANK_VERSION: BACKRANK_SELECTION,
            DEFAULT_BACKRANK_VERSION: None,
        }
        if version in fixed:
            return item.get("selection") == fixed[version]
        if version == MIXED_BACKRANK_VERSION:
            return [":".join(pair) for pair in mixed_pairs(item.get("selection"))] == item.get(
                "selection"
            )
        return version == SELECTED_VERSION and (
            normalize(item.get("selection")) == item.get("selection")
        )
    except (ValueError, TypeError):
        return False


def request_version(chosen):
    if chosen is None:
        return DEFAULT_BACKRANK_VERSION
    if chosen == BACKRANK_SELECTION:
        return BACKRANK_VERSION
    if BACKRANK_SELECTION[0] in chosen:
        return MIXED_BACKRANK_VERSION
    return SELECTED_VERSION
