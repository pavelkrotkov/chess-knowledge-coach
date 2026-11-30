"""Choose an owned fork example and preserve its supporting bindings."""

from itertools import islice


def _options(db, subject, group, choice, budget):
    from .coaching_practice_source import available, resolve_example
    from .tactical_course_deadline import PreviewDeadline

    examples = [
        item for item in group["lesson"]["examples"] if item["evidence_id"] != choice["evidence_id"]
    ]
    try:
        with budget.scope(snapshot=True):
            return [
                choice,
                *islice(available(db, subject, group["lesson"], examples, resolve_example), 2),
            ]
    except PreviewDeadline:
        budget.check()
        return [choice]


def choose(db, subject, corpus, group, choice, owned, bindings, budget, roles):
    from .tactical_course_chapters import owned_chapter
    from .tactical_course_fork_practice import related
    from .tactical_course_fork_roles import compose as fork_compose

    choices = _options(db, subject, group, choice, budget)
    item, reason = related(db, subject, corpus, choice, budget, choices=choices)
    winner = next(
        (
            candidate
            for candidate in choices
            if item and candidate["evidence_id"] == item["source"]["binding"]["evidence_id"]
        ),
        None,
    )
    if item is not None and winner is None:
        raise ValueError("related source differs from selected choices")
    if winner and winner["evidence_id"] != choice["evidence_id"]:
        evidence_id = winner["evidence_id"]
        examples = group["lesson"]["examples"]
        reordered = sorted(examples, key=lambda example: example["evidence_id"] != evidence_id)
        group = {**group, "lesson": {**group["lesson"], "examples": reordered}}
        bindings = sorted(bindings, key=lambda binding: binding["evidence_id"] != evidence_id)
        choice = winner
        with budget.scope(snapshot=True):
            owned = owned_chapter(db, subject, group, choice, bindings, illustrated=True)
    return group, choice, bindings, item, reason, fork_compose(owned, item, budget, roles)
