"""Compose the selected family course roles."""

from .tactical_course_capture_roles import compose
from .tactical_course_resolve import related


def chapters(
    db,
    subject,
    corpus,
    choice,
    owned,
    budget,
    *,
    group,
    bindings,
    thematic,
    named,
    roles,
    fork,
    protection,
    mate,
    backrank,
):
    if backrank and choice["kind"] == "back_rank_defense":
        from .tactical_course_backrank import related as backrank_related
        from .tactical_course_backrank_roles import compose as backrank_compose

        item, reason = backrank_related(db, subject, corpus, choice, budget)
        return (
            item,
            reason,
            backrank_compose(db, subject, owned, item, budget),
            group,
            choice,
            bindings,
        )
    if fork and choice["kind"] == "fork":
        from .tactical_course_fork_choice import choose

        group, choice, bindings, item, reason, composed = choose(
            db, subject, corpus, group, choice, owned, bindings, budget, roles
        )
        return item, reason, composed, group, choice, bindings
    item, reason = related(db, subject, corpus, choice, budget, thematic=thematic, named=named)
    if mate and choice["kind"] in {"mate", "short_mate"}:
        from .tactical_course_mate_roles import compose as mate_compose

        return item, reason, mate_compose(owned, item), group, choice, bindings
    if protection:
        from .tactical_course_protection_roles import compose as protection_compose

        return item, reason, protection_compose(owned, item), group, choice, bindings
    return item, reason, compose(choice, owned, item, roles), group, choice, bindings
