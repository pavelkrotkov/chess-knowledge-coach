"""Interrupt blocking network operations at the total worker deadline."""

import signal
import threading
import time
from contextlib import contextmanager

from .pipeline_network_response import BudgetExceeded


class WorkerContextError(RuntimeError):
    """The synchronous worker does not own a safe process timer."""


def _expired(signum, frame) -> None:
    raise BudgetExceeded("network deadline exceeded")


def validate_worker_context() -> None:
    if threading.current_thread() is not threading.main_thread():
        raise WorkerContextError("network worker requires a dedicated process main thread")
    if any(signal.getitimer(signal.ITIMER_REAL)):
        raise WorkerContextError("network worker cannot replace an active process timer")


@contextmanager
def network_deadline(seconds: float):
    validate_worker_context()
    previous = signal.getsignal(signal.SIGALRM)
    signal.signal(signal.SIGALRM, _expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


@contextmanager
def suspend():
    """Pause this worker's network alarm while a bounded source check owns it."""
    if signal.getsignal(signal.SIGALRM) is not _expired:
        raise WorkerContextError("network worker does not own the deadline")
    remaining, interval = signal.setitimer(signal.ITIMER_REAL, 0)
    if remaining <= 0 or interval:
        raise WorkerContextError("network worker deadline unavailable")
    expires = time.monotonic() + remaining
    try:
        yield
    finally:
        remaining = expires - time.monotonic()
        if remaining <= 0:
            raise BudgetExceeded("network deadline exceeded")
        signal.setitimer(signal.ITIMER_REAL, remaining)
