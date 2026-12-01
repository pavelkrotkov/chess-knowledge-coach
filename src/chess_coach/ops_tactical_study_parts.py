"""Inspect the qualified parent layout for an operator's part selection."""

import os

from .course_parts import partition
from .course_paths import paths
from .study_session import locked
from .tactical_export_groups import course_groups
from .tactical_export_input import load
from .tactical_study_current import revalidate
from .tactical_study_part_receipt import exact
from .tactical_study_path import planning as private_planning


def describe_locked(root, export_path, expected_hash):
    """Qualify the whole parent before returning the exact part selection hashes."""
    private_planning(root, os.environ["CHESS_SUBJECT"])
    database, planning, _, _ = paths(root, export_path, export_path, output=False)
    with locked(database, planning):
        export = load(root, export_path)
        with revalidate(database, export, expected_hash, project_root=root):
            layout = partition(course_groups(export["export"]), expected_hash)
            return {
                "manifest_sha256": layout["sha256"],
                "parts": [
                    {key: part[key] for key in ("number", "sha256", "indices")}
                    for part in layout["parts"]
                ],
            }


def result(url, directory, target, learner):
    link = exact(directory, learner, target)
    if not link or link["url"] != url:
        raise ValueError("part receipt unavailable")
    return {"url": url, "parent_complete": False}
