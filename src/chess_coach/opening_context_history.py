"""Collect bounded, attributable early opening contexts from original games."""

from .opening_branch_early_cohort import PARENTS_PER_COLOR as PARENTS_PER_COLOR
from .opening_branch_early_cohort import ordered as ordered
from .opening_context_game import game as checked_game
from .opening_explore_recent import recent
from .style_schedule_budget import GameLimitExceeded


def sample(db, learner, budget, *, include_occurrences=False):
    with budget.scope(snapshot=False):
        games, coverage = recent(db, learner)
    contexts = {"white": {}, "black": {}}
    observed = set()
    failed = 0
    checked = []
    occurrences, identities = {}, set()
    for game, color in games:
        try:
            with budget.scope(snapshot=True):
                values, fingerprint, identity, found = checked_game(
                    db, learner, game, color, budget
                )
        except (ValueError, TypeError, IndexError, StopIteration, GameLimitExceeded):
            failed += 1
            checked.append((game["id"], color, None))
            continue
        if not remember(occurrences, identities, identity, color, found):
            failed += 1
            checked.append((game["id"], color, None))
            continue
        checked.append((game["id"], color, fingerprint))
        for parent, path, move in values:
            key = (parent, path)
            contexts[color][key] = contexts[color].get(key, 0) + 1
            observed.add((color, parent, move))
    incomplete = failed > 0 or any(coverage.values())
    result = games, coverage, contexts, observed, failed, incomplete, checked
    return (*result, occurrences) if include_occurrences else result


def remember(occurrences, identities, identity, color, found):
    if identity in identities:
        return False
    identities.add(identity)
    for parent, path, occurrence in found:
        occurrences.setdefault((color, parent, path), []).append(occurrence)
    return True
