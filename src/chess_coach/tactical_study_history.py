"""Recover exact historical part links when the current offer is unavailable."""

from pathlib import Path

from .tactical_study_multipart import targets
from .tactical_study_part_progress import progress


def history(db, root, learner):
    """Read retained receipt links without claiming that the parent is current."""
    from .opening_queue_files import read
    from .opening_queue_location import location
    from .tactical_export_input import load
    from .tactical_study_preview import preview
    from .tactical_study_request import SLOT
    from .tactical_study_slot import valid

    try:
        directory, database = location(db, root, learner)
        item = read(directory / SLOT)
        if not valid(item, database, learner) or not isinstance(item.get("selection"), dict):
            return []
        envelope = load(Path(root), directory / item["file"])
        preview(envelope, item["version"])
        selection = {"mode": "all", "manifest_sha256": item["selection"]["manifest_sha256"]}
        items = targets(envelope["export"], item["version"], selection)
        return [row for row in progress(directory, learner, items) if row["receipt"]]
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        return []
