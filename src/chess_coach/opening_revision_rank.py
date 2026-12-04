"""Describe qualified subsets without treating missing evidence as zero."""

from .opening_revision_burden import burden
from .opening_revision_fit import fit as fit


def _choices(rows, field):
    return list(
        dict.fromkeys(
            item["selection"] for row in rows if (item := row.get(field, {})).get("selection")
        )
    )


def _winner(rows, field, eligible, preference):
    if len(eligible) == 1:
        return eligible[0]
    if field != "development" or len(eligible) != 2:
        return None
    pair = [row for row in rows if row.get(field, {}).get("selection") in eligible]
    return burden(pair[0], pair[1], preference) if len(pair) == 2 else None


def selected(rows, field, *, preparation_preference=None):
    eligible = _choices(rows, field)
    winner = _winner(rows, field, eligible, preparation_preference)
    return {
        "eligible": eligible,
        "winner": winner,
        "tie": len(eligible) > 1 and winner is None,
        "provisional": any(row.get(field, {}).get("status") == "provisional" for row in rows),
        "scope": "checked_pairs_only" if field == "fit" else "eligible_experiments_only",
    }
