"""Advance only the next missing exact part in one bounded worker turn."""

from pathlib import Path

from .study_remote import StudyError
from .tactical_course_deadline import PreviewDeadline
from .tactical_export_input import load
from .tactical_study_current import revalidate
from .tactical_study_multipart import targets
from .tactical_study_part_intents import require_no_other_pending
from .tactical_study_part_progress import progress
from .tactical_study_preview import preview
from .tactical_study_receipt import exact


def publish_next(root, directory, learner, item, envelope, publish):
    course = envelope["export"]
    selection = item["selection"]
    items = targets(course, item["version"], selection)
    rows = progress(directory, learner, items)
    missing = next((i for i, row in enumerate(rows) if not row["receipt"]), None)
    if missing is None:
        with revalidate(
            Path(item["database"][0]),
            envelope,
            item["version"],
            project_root=root,
            subject=learner,
            corpus=item["corpus"],
        ):
            return "complete"
    all_items = targets(
        course, item["version"], {"mode": "all", "manifest_sha256": selection["manifest_sha256"]}
    )
    require_no_other_pending(
        directory, learner, all_items, items[missing]["target"]["course_sha256"]
    )
    publish(
        root, directory / item["file"], item["version"], queued=True, part=items[missing]["request"]
    )
    rows = progress(directory, learner, items)
    return "complete" if all(row["receipt"] for row in rows) else "incomplete"


def publish_task(root, directory, learner, item, publish):
    try:
        envelope = load(root, directory / item["file"])
        preview(envelope, item["version"])
        course = envelope["export"]
        if item.get("selection") is not None:
            return publish_next(root, directory, learner, item, envelope, publish)
        if not exact(directory, learner, item["version"], course):
            publish(root, directory / item["file"], item["version"], queued=True)
        return "complete"
    except StudyError:
        return "incomplete"
    except ValueError:
        return "stale"
    except (Exception, PreviewDeadline):
        return "incomplete"
