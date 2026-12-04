"""Read checked public family demand under the current profile binding."""

from .opening_branch_target_association import associate
from .opening_integrated_catalog import windows
from .opening_integrated_rows import family

KINDS = (
    "fork",
    "prevention",
    "pin_prevention",
    "protection",
    "mate",
    "double_mate",
    "discovery_mate",
    "discovery_material",
    "discovery_material_prevention",
    "discovery_mate_prevention",
    "created_backrank",
    "anchored_backrank",
)


def _read_rows(session, budget):
    rows, raw = [], {}
    for kind in KINDS:
        for window in windows(kind):
            budget.check()
            value, legacy = session.read(kind, window)
            raw[kind, window] = value
            rows.append(family(kind, window, value))
            if kind == "fork" and window == "initial":
                raw["capture", window] = legacy or value
                rows.append(family("capture", window, raw["capture", window]))
    return rows, raw


def read(session, targets, budget, *, branch="played", incomplete=False):
    rows, raw = _read_rows(session, budget)
    label = "alternative" if branch == "candidate" else branch
    for target in targets:
        budget.check()
        target["public"] = associate(session, target, raw, label, incomplete)
    return rows
