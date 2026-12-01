"""Reconstruct ordered targets from an exact parent-bound part request."""

from .course_part_document import target
from .course_parts import partition
from .tactical_export_groups import course_groups
from .tactical_study_part import select, selected


def validate(course, parent, selection):
    if selection is None:
        select(course, parent, None)
        return None
    return targets(course, parent, selection)


def targets(course, parent, selection):
    layout = partition(course_groups(course), parent)
    parts = _parts(layout, selection)
    return [
        {
            "number": part["number"],
            "request": {
                "number": part["number"],
                "sha256": part["sha256"],
                "manifest_sha256": layout["sha256"],
            },
            "target": target(layout, part),
        }
        for part in parts
    ]


def _parts(layout, selection):
    if not isinstance(selection, dict) or selection.get("manifest_sha256") != layout["sha256"]:
        raise ValueError("course parts changed")
    mode = selection.get("mode")
    if layout["part_count"] < 2:
        raise ValueError("course part request unavailable")
    if mode == "part":
        request = {key: value for key, value in selection.items() if key != "mode"}
        return [selected(layout, request)]
    if (mode, set(selection)) == ("all", {"mode", "manifest_sha256"}):
        return layout["parts"]
    raise ValueError("course part request unavailable")
