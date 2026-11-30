"""Rebuild and compare the exact source-linked worked chapters."""

from .course_guidance import challenge
from .objective_fork_contract import VERSION as LEGACY_FORK_VERSION
from .tactical_course_familiar import familiarity
from .tactical_course_protection import source as teaching_source
from .tactical_course_related import unfamiliar
from .tactical_course_resolve import related as current_related
from .tactical_export_compare import compare
from .tactical_export_owned import verify as verify_owned
from .tactical_export_sources import choice


def verify(
    db,
    subject,
    corpus,
    pattern,
    lesson,
    chapters,
    budget,
    *,
    modern=False,
    thematic=False,
    artifact=None,
    named=False,
    roles=False,
):
    owned_saved = chapters[1] if roles else chapters[0]
    selected = _selected(db, subject, pattern, lesson, owned_saved, budget, modern, roles)
    verify_owned(db, subject, pattern, lesson, chapters, budget, selected, roles)
    if len(chapters) == (2 if roles else 1):
        return
    _related(
        db,
        subject,
        corpus,
        selected,
        chapters[-1],
        budget,
        modern,
        thematic,
        artifact,
        named,
        roles,
    )


def _related(
    db, subject, corpus, selected, saved, budget, modern, thematic, artifact, named, roles
):
    from .tactical_course_thematic import VERSION as THEMATIC_BINDING

    if selected["kind"] == "back_rank_defense":
        from .tactical_course_backrank import related as backrank_related

        related, _ = backrank_related(
            db, subject, corpus, selected, budget, artifact=artifact, saved=saved["source"]
        )
    elif named and selected["kind"] == "fork":
        from .tactical_course_fork_practice import related as fork_related

        related, _ = fork_related(
            db, subject, corpus, selected, budget, artifact=artifact, saved=saved["source"]
        )
    elif named or (
        thematic and saved["source"].get("binding", {}).get("version") == THEMATIC_BINDING
    ):
        related, _ = current_related(
            db, subject, corpus, selected, budget, thematic=True, artifact=artifact, named=named
        )
    else:
        related = _legacy_related(db, subject, corpus, selected, budget, modern)
    with budget.scope(snapshot=False):
        compare(saved, related, gamebook=named, roles=roles, kind=selected["kind"])


def _legacy_related(db, subject, corpus, selected, budget, modern):
    source = None
    if modern and selected["kind"] == "protection":
        with budget.scope(snapshot=True):
            source = teaching_source(db, subject, selected)
    familiar_data = familiarity(db, subject, budget)
    with budget.scope(snapshot=False):
        return unfamiliar(
            db, subject, corpus, selected, familiar_data=familiar_data, teaching_source=source
        )


def _selected(db, subject, pattern, lesson, chapter, budget, modern, roles):
    selected = choice(
        db, subject, lesson, budget, protection=roles and pattern["kind"] == "protection"
    )
    if selected["kind"] != pattern["kind"] or pattern["local_challenge"] != challenge(
        selected, protection=modern
    ):
        raise ValueError("selected source differs")
    # Existing worked chapters retain the source version they recorded.
    if selected["kind"] == "fork" and chapter["source"]["version"] == LEGACY_FORK_VERSION:
        selected = {**selected, "version": LEGACY_FORK_VERSION}
    return selected
