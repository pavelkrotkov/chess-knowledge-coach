"""Reconcile the exact per-part receipt and unresolved delivery inventory."""

from .tactical_study_part_receipt import exact


def progress(directory, learner, items):
    hashes = [item["target"]["course_sha256"] for item in items]
    if len(hashes) != len(set(hashes)):
        raise ValueError("duplicate course part")
    rows = [
        {"number": item["number"], "receipt": exact(directory, learner, item["target"])}
        for item in items
    ]
    studies = [row["receipt"]["url"].rsplit("/", 1)[0] for row in rows if row["receipt"]]
    if len(studies) != len(set(studies)):
        raise ValueError("conflicting course part receipts")
    return rows


def request_complete(directory, learner, item, course):
    from .tactical_study_multipart import targets
    from .tactical_study_receipt import exact as whole_receipt

    selection = item.get("selection")
    if selection is None:
        return whole_receipt(directory, learner, item["version"], course) is not None
    items = targets(course, item["version"], selection)
    from .tactical_study_part_intents import require_no_other_pending

    all_items = targets(
        course, item["version"], {"mode": "all", "manifest_sha256": selection["manifest_sha256"]}
    )
    require_no_other_pending(directory, learner, all_items, "")
    return all(row["receipt"] for row in progress(directory, learner, items))


def admit(directory, learner, course, parent, selection):
    """Bind the request to the only part that can safely advance next."""
    from .tactical_study_multipart import targets
    from .tactical_study_part_intents import require_no_other_pending

    if selection is None:
        return
    requested = targets(course, parent, selection)
    rows = progress(directory, learner, requested)
    missing = next((i for i, row in enumerate(rows) if not row["receipt"]), None)
    current = requested[missing]["target"]["course_sha256"] if missing is not None else ""
    all_parts = targets(
        course, parent, {"mode": "all", "manifest_sha256": selection["manifest_sha256"]}
    )
    require_no_other_pending(directory, learner, all_parts, current)
