"""Describe observed scheduled completions, independently of capture availability."""

from .scheduled_review_history import history, windows
from .scheduled_review_priority import prioritize
from .scheduled_review_receipts import completion

INVALID = (
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
    OverflowError,
    RecursionError,
    OSError,
)


def _receipts(points, subject, sessions, attempts):
    # Count only completed enrollments as receipts. Unenrolled sessions and
    # still-pending attempts must not inflate the timing denominator.
    valid = {}
    assisted = pending = outside = 0
    for row in sessions:
        points.check()
        if row["receipt"] is None:
            if row["item_id"] is None:
                outside += 1
            else:
                pending += 1
            continue
        try:
            entry = completion(points, subject, row, attempts)
        except INVALID:
            # The scheduler history still contains this write. Omitting its
            # receipt therefore cannot bridge a gap in the chain.
            continue
        if entry is None:
            assisted += 1
        else:
            valid[row["training_attempt_id"]] = entry
    return valid, assisted, pending, outside


def _compare(valid, previous, cutoff):
    first = 0
    pairs = []
    # A missing older receipt is different from a proved first review.
    # Only the all-items scheduler window can prove the latter.
    for key, current in valid.items():
        prior = previous[key]
        if prior is None and not cutoff:
            first += 1
        elif prior in valid:
            due = valid[prior]["due"]
            pairs.append(
                {
                    **current,
                    "target": due,
                    "early": current["when"] < due,
                    "prior": valid[prior]["attempt"],
                }
            )
    return first, sorted(pairs, key=lambda entry: entry["when"], reverse=True)


def report(points, subject, requested=()):
    sessions, rows, limited, cutoff = windows(points.db, subject)
    attempts, previous = history(rows)
    sessions, choices, selected = prioritize(points, subject, sessions, requested)
    valid, assisted, pending, outside = _receipts(points, subject, sessions, attempts)
    first, pairs = _compare(valid, previous, cutoff)
    early = sum(pair["early"] for pair in pairs)
    # Each inspected session contributes to exactly one category. This also
    # counts receipts outside the attempt window or the lookup allowance.
    receipts = len(sessions) - outside - pending
    return dict(
        choices=choices,
        selected=selected,
        invalid_choice=bool(requested) and not selected,
        inspected=len(sessions),
        receipts=receipts,
        limited=limited,
        cutoff=cutoff,
        lookups=points.limited,
        first=first,
        assisted=assisted,
        pending=pending,
        outside=outside,
        unknown=receipts - first - assisted - len(pairs),
        pairs=pairs,
        early=early,
        on_time=len(pairs) - early,
    )
