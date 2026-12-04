"""Validate the complete selected early-parent occurrence sample."""

PARENTS_PER_COLOR = 2


def sample_cohort(db, learner, color, parent, path, candidates, budget):
    from .opening_context_history import sample

    result = sample(db, learner, budget, include_occurrences=True)
    _games, _coverage, contexts, _seen, _failed, incomplete, _checked, occurrences = result
    key = (parent, tuple(path))
    if incomplete or key not in dict(ordered(contexts[color])[0]):
        raise ValueError("early context sample incomplete or unselected")
    values = occurrences.get((color, *key), [])
    return _match(values, candidates)


def _match(values, candidates):
    by_id = {(item.game_id, item.position_id): item for item in values}
    requested = [(item["game_id"], item["position_id"]) for item in candidates]
    if len(by_id) != len(values) or len(requested) != len(values) or set(requested) != set(by_id):
        raise ValueError("early parent cohort incomplete")
    return [by_id[key] for key in requested]


def ordered(contexts):
    values = sorted(contexts.items(), key=lambda item: (-item[1], item[0]))
    more = len(values) > PARENTS_PER_COLOR
    tied = more and values[PARENTS_PER_COLOR - 1][1] == values[PARENTS_PER_COLOR][1]
    return values[:PARENTS_PER_COLOR], max(0, len(values) - PARENTS_PER_COLOR), tied
