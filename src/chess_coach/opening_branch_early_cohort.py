"""Validate the complete selected early-parent sample for an occurrence scope."""

from .opening_context_history import ordered, sample


def sample_cohort(db, learner, color, parent, path, candidates, budget):
    games, _coverage, contexts, _seen, _failed, incomplete, _checked = sample(db, learner, budget)
    if incomplete:
        raise ValueError("early context sample incomplete")
    key = (parent, tuple(path))
    selected, _omitted, _tied = ordered(contexts[color])
    if key not in dict(selected):
        raise ValueError("early parent was not selected")
    if contexts[color].get(key) != len(candidates):
        raise ValueError("early parent cohort incomplete")
    return {game["id"]: game for game, side in games if side == color}
