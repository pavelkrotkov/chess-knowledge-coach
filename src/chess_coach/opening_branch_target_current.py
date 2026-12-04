"""Recheck saved mate and back-rank lineage without re-solving."""

from .back_rank_evidence import currentness as back_rank_currentness
from .evidence_review_state import _summary, evidence_row
from .mate_evidence import currentness as mate_currentness
from .opening_branch_target_fact_rows import summary_bounded


def current(db, row, item):
    state = item["currentness"]
    if state != "currentness unverified":
        return state
    checks = {
        "back-rank-observation-mapper": back_rank_currentness,
        "bounded-mate-observation-mapper": mate_currentness,
    }
    check = checks.get(row["mapping_producer"])
    if check is None:
        return state
    if not summary_bounded(db, row["id"]):
        return "saved evidence exceeds bounds"
    evidence = _summary(evidence_row(db, row["id"]))
    return "stored proof current" if check(db, evidence) == "current" else "stale"
