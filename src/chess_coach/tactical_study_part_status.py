"""Report multipart progress and retain historical verified links."""

from .course_parts import partition
from .tactical_export_groups import course_groups
from .tactical_study_multipart import targets
from .tactical_study_part_progress import progress


def summary(directory, learner, course, version, item, state):
    layout = partition(course_groups(course), version)
    if layout["part_count"] < 2:
        return {}
    items = targets(course, version, {"mode": "all", "manifest_sha256": layout["sha256"]})
    rows = progress(directory, learner, items)
    complete = (
        state == "complete"
        and item.get("selection", {}).get("mode") == "all"
        and all(row["receipt"] for row in rows)
        and offer_currentness(course)
    )
    return {"parts": rows, "parent_complete": complete}


def offer_currentness(course):
    """Interpret coverage of the currentness check already run by the offer reader."""
    from .tactical_course import QUALIFIED_FORK_VERSIONS, SELECTED_BACKRANK_VERSION
    from .tactical_course_fork_provenance import READ_VERSIONS

    kind = course["kind"].replace("-export-v", "-v")
    if kind not in QUALIFIED_FORK_VERSIONS and kind != SELECTED_BACKRANK_VERSION:
        return False
    return kind not in READ_VERSIONS or all(
        pattern["kind"] != "protection" for pattern in course["patterns"]
    )
