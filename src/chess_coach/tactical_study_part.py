"""Derive a publisher target from an exact qualified parent course."""

from .course_parts import partition
from .tactical_export_groups import course_groups


def select(course, parent, requested):
    layout = partition(course_groups(course), parent)
    if requested is None:
        if layout["part_count"] != 1:
            raise ValueError("choose a course part")
        return {"course": course, "course_sha256": parent}
    part = selected(layout, requested)
    if layout["part_count"] == 1:
        raise ValueError("a single course uses its original Study")
    binding = {key: part[key] for key in ("parent_sha256", "number", "count", "indices")}
    binding["manifest_sha256"] = layout["sha256"]
    return {
        "course": {key: value for key, value in part.items() if key != "sha256"},
        "course_sha256": part["sha256"],
        "multipart": binding,
    }


def selected(layout, requested):
    if not isinstance(requested, dict) or set(requested) != {"number", "sha256", "manifest_sha256"}:
        raise ValueError("course part selection unavailable")
    number = requested["number"]
    if type(number) is not int or not 1 <= number <= layout["part_count"]:
        raise ValueError("course part selection unavailable")
    part = layout["parts"][number - 1]
    if requested["manifest_sha256"] != layout["sha256"] or requested["sha256"] != part["sha256"]:
        raise ValueError("course part changed")
    return part
