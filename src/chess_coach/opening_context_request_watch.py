"""Bind and confirm source paths used by selected candidate items."""

from .opening_context_launch_watch import paths as source_paths
from .opening_integrated_public_capture import _directory
from .opening_study_source import fingerprint


def _source_snapshot(root, subject, items):
    paths = source_paths(root, subject, {"items": items}, include_intents=False)
    directory, watched = paths[0], sorted(paths[1:])
    return _directory(directory), watched, fingerprint(watched)


def _confirm_sources(root, subject, items, expected, budget):
    budget.check()
    if _source_snapshot(root, subject, items) != expected:
        raise ValueError("opening comparison source changed")
    budget.check()


def _confirm_snapshot(directory, expected, budget):
    identity, watched, values = expected
    budget.check()
    if _directory(directory) != identity or fingerprint(watched) != values:
        raise ValueError("opening comparison source changed")
    budget.check()
