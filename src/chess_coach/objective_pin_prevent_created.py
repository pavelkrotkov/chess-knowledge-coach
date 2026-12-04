"""Verify only supported newly created opponent pins after a defense."""

from .objective_pin_prevent_guard import prepare as _prepare
from .objective_pin_prevent_guard import safe as _safe
from .objective_pin_prevent_match import matches
from .pin_scan import scan


def judge(board, move, named, *, check=None, on_proof=None):
    options = {"check": check} if check is not None else {}
    after, reason = _prepare(board, move, **options)
    if reason:
        return "unresolved", reason, None
    found = _scan(after, options, on_proof)
    if found is None:
        return "unresolved", "pin_scan_unavailable", None
    witness = next((item for item in found["proven"] if matches(item, move, named)), None)
    if witness:
        return "incorrect", "named_created_pin_proved", witness
    if not _safe(found, after, **options):
        return "unresolved", "pin_or_compensation_unresolved", None
    return "correct", "supported_new_pin_prevented", None


def _scan(board, options, on_proof):
    if on_proof is not None:
        options = {**options, "on_proof": on_proof}
    return scan(board, **options)
