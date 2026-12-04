"""Finalize the complete revision result after serialization."""

from .opening_branch_scope import exact
from .opening_revision_current import confirm


def finish(db, root, learner, report, first):
    """Recheck each bound input after private rendering."""
    if "_target_scope" in report:
        scope = exact(
            db, learner, report["branch"], report["_budget"], selection=report["_target_selection"]
        )
        if scope != report["_target_scope"]:
            raise ValueError("opening cohort changed")
    first()
    if "_revision_confirmation" in report:
        confirm(db, root, learner, report, *report["_revision_confirmation"])
    for check in report.get("_candidate_confirms", ()):
        check()
    _style_current(db, root, learner, report)
    if db.connection.execute("PRAGMA data_version").fetchone()[0] != report["_version"]:
        raise ValueError("opening sample changed")
    report["_budget"].check()


def _style_current(db, root, learner, report):
    import time

    from .style_projection_read import read as read_projection

    if "_style_confirmation" in report:
        deadline, previous = report["_style_confirmation"]
        if read_projection(root, learner, database=db.path, deadline=deadline) != previous:
            raise ValueError("owned style projection changed")
        if time.monotonic() >= deadline:
            raise ValueError("owned style deadline reached")
