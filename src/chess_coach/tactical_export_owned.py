"""Reconstruct and compare the selected course owned roles."""

from .tactical_course_chapters import owned_chapter
from .tactical_course_presentation import VERSION as FORK_PRESENTATION
from .tactical_export_compare import compare


def verify(db, subject, pattern, lesson, chapters, budget, selected, roles):
    owned_saved = chapters[1] if roles else chapters[0]
    with budget.scope(snapshot=True):
        owned = owned_chapter(
            db,
            subject,
            {"lesson": lesson},
            selected,
            pattern["supporting_sources"],
            illustrated=owned_saved.get("presentation", {}).get("version") == FORK_PRESENTATION,
        )
    with budget.scope(snapshot=False):
        if roles:
            if pattern["kind"] == "back_rank_defense":
                from .tactical_course_backrank_roles import explanation

                compare(chapters[0], explanation(db, subject, owned))
                compare(owned_saved, {**owned, "role": "worked"})
                return
            if pattern["kind"] == "protection":
                from .tactical_course_protection_roles import explanation
            elif pattern["kind"] == "fork":
                from .tactical_course_fork_roles import explanation
            elif pattern["kind"] in {"mate", "short_mate"}:
                from .tactical_course_mate_roles import explanation
            else:
                from .tactical_course_capture_roles import explanation

            compare(chapters[0], explanation(owned))
            owned = {**owned, "role": "worked"}
        compare(owned_saved, owned)
