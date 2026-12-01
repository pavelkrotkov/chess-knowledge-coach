"""Rebind same-operation part exposure to its independently derived parent."""

from contextlib import contextmanager
from contextvars import ContextVar

_parent: ContextVar[tuple[dict, str] | None] = ContextVar("tactical_study_parent", default=None)


@contextmanager
def qualified_parent(course, parent):
    token = _parent.set((course, parent))
    try:
        yield
    finally:
        _parent.reset(token)


def own_part(state, parent):
    from .tactical_study_part import select
    from .tactical_study_part_membership import matches

    current = _parent.get()
    delivery = state.get("tactical_delivery")
    if current is None or current[1] != parent or not isinstance(delivery, dict):
        return False
    binding = delivery.get("multipart")
    if not isinstance(binding, dict):
        return False
    try:
        target = select(
            current[0],
            parent,
            {
                "number": binding.get("number"),
                "sha256": state.get("course_sha256"),
                "manifest_sha256": binding.get("manifest_sha256"),
            },
        )
        return matches(state, target)
    except (ValueError, KeyError, TypeError, IndexError):
        return False
