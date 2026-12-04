"""Read one artifact under an already validated request-local source binding."""

from .opening_integrated_public_special import special
from .opening_public_proof_read_selection import qualified, select
from .opening_public_proof_source import check
from .opening_public_proof_versions import current
from .opening_public_proof_window import choose, validate_window


def _selected(session, kind, window):
    if kind in {"protection", "capture_pv", "defense_pv"}:
        return select(
            session.directory,
            session.identity,
            session.root,
            session.subject,
            session.deadline,
            window,
            kind,
        )
    if kind == "fork" and window == "initial":
        return (*current(session.directory, session.identity), None)
    validate_window(kind, window)
    if session.full is None:
        return None, None, None
    chosen = choose(session.identity, session.full, kind, window)
    value, legacy = current(session.directory, session.identity, chosen=chosen)
    return value, legacy, session.full


def selected(session, kind, window):
    check(session.deadline)
    value, legacy, full = _selected(session, kind, window)
    if value is None or not qualified(kind, value, full):
        return None, None
    if kind not in value["binding"]["policy"]:
        return None, value
    special(session, kind, value)
    check(session.deadline)
    return value, legacy
