"""Revalidate and assemble a small ordered set of tactical patterns."""

from .tactical_course_budget import PreviewUnavailable
from .tactical_course_evidence import pattern as _pattern
from .tactical_course_protection import identity as protection_identity
from .tactical_course_resolve import own
from .tactical_course_role_select import chapters as _chapters

MAX_PATTERNS = 3


def assemble(
    db,
    subject,
    corpus,
    groups,
    budget,
    *,
    allow_empty=False,
    thematic=False,
    named=False,
    roles=False,
    fork=False,
    protection=False,
    mate=False,
    backrank=False,
):
    patterns, chapters, unavailable = [], [], []
    for index, group in enumerate(groups):
        if len(patterns) >= MAX_PATTERNS:
            return patterns, chapters, unavailable, len(groups) - index
        pair = {"skill": group["lesson"]["skill"], "operation": group["lesson"]["operation"]}
        protection_group = protection and pair == {"skill": "hanging_piece", "operation": "prevent"}
        options = {"identity_for": protection_identity} if protection_group else {}
        result = own(db, subject, group, budget, **options)
        if not isinstance(result, tuple):
            unavailable.append({**pair, "reason": result or "owned source unavailable"})
            continue
        choice, own_chapter, bindings = result
        item, reason, chapters_for_pattern, group, choice, bindings = _chapters(
            db,
            subject,
            corpus,
            choice,
            own_chapter,
            budget,
            thematic=thematic,
            named=named,
            roles=roles,
            fork=fork,
            protection=protection_group,
            mate=mate,
            backrank=backrank,
            group=group,
            bindings=bindings,
        )
        patterns.append(_pattern(group, choice, bindings))
        if item is None:
            unavailable.append({**pair, "reason": reason})
        chapters.extend(chapters_for_pattern)
    _require_patterns(patterns, allow_empty)
    return patterns, chapters, unavailable, 0


def _require_patterns(patterns, allow_empty):
    if not patterns and not allow_empty:
        raise PreviewUnavailable("no supported recurring patterns")
