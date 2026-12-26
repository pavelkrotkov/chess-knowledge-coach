"""Select only the explicitly qualified learning policies."""

from .unified_corpus_mate import GOAL, is_source
from .unified_defense_schedule import SOURCE as DEFENSE_SOURCE
from .unified_defense_schedule import is_source as defense_source
from .unified_training_canonical_promotion import FORCED_SOURCE, is_forced_source
from .unified_training_canonical_promotion import SOURCE as CANONICAL_SOURCE
from .unified_training_canonical_promotion import is_source as canonical_source
from .unified_training_owned_capture import SOURCE as CAPTURE_SOURCE
from .unified_training_owned_capture import is_source as capture_source
from .unified_training_owned_fork import SOURCE as FORK_SOURCE
from .unified_training_owned_fork import is_source as fork_source
from .unified_training_public_mate import SOURCE as PUBLIC_SOURCE
from .unified_training_public_mate import is_source as public_source


def policy(row, goal, training, created):
    if not training or not created:
        raise ValueError("new qualified training is unavailable")
    if goal is None:
        return _owned_policy(row)
    if goal == GOAL and is_source(row):
        return None, None
    raise ValueError("new qualified training is unavailable")


def _owned_policy(row):
    if is_forced_source(row):
        return FORCED_SOURCE, "promotion"
    if canonical_source(row):
        return CANONICAL_SOURCE, "promotion"
    if public_source(row):
        return PUBLIC_SOURCE, "mate_in_one"
    if capture_source(row):
        return CAPTURE_SOURCE, "hanging_piece"
    if defense_source(row):
        return DEFENSE_SOURCE, "fork"
    if fork_source(row):
        return FORK_SOURCE, "fork"
    raise ValueError("new qualified training is unavailable")
