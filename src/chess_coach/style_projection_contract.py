"""Owned style projection binding and public bounds."""

from .deep_selection_source import learner_key
from .fact_fingerprint import canonical, digest

VERSION = "owned-style-projection-v1"
PREFIX = "style-choice-projection"
PREPARE_SECONDS = 60
READ_SECONDS = 12


def key(binding, learner):
    return digest(canonical({"version": VERSION, "learner": learner_key(learner), **binding}))
