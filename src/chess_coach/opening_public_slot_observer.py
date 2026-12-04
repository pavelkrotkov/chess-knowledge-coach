"""Capture exact prepared slots before and after private reads."""

from contextlib import contextmanager
from contextvars import ContextVar

from .opening_study_source import fingerprint

MAX_SLOTS = 72
_OBSERVER = ContextVar("proof_slot_observer", default=None)


@contextmanager
def observe_slots(callback):
    token = _OBSERVER.set(callback)
    try:
        yield
    finally:
        _OBSERVER.reset(token)


def observer():
    return _OBSERVER.get()


def captured(self, paths):
    try:
        values = fingerprint(paths)
        for path, value in zip(paths, values, strict=True):
            if path in self.slots and self.slots[path] != value:
                raise ValueError("public source changed")
            self.slots[path] = value
        if len(self.slots) > MAX_SLOTS:
            raise ValueError("public source limit")
    except Exception:
        self.poisoned = True
        raise

    def confirm():
        try:
            if fingerprint(paths) != values:
                raise ValueError("public source changed")
        except Exception:
            self.poisoned = True
            raise

    return confirm
