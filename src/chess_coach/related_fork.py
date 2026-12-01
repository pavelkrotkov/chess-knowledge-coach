"""Retrieve source-bound first-ply fork execution transfers."""

from .fork_difficulty_selection import options, scoped
from .related_capture import present
from .related_fork_features import fork_features
from .related_fork_match import candidate
from .related_fork_source import source_for_evidence
from .related_transfer_select import select

VERSION = "fork-execute-transfer-v1"


def selection(db, subject, evidence_id, corpus_version, *, familiar_data=None, difficulty=None):
    source = source_for_evidence(db, subject, evidence_id)
    selection_options = options(difficulty) or {"score": candidate}
    selected = select(
        db,
        subject,
        source,
        corpus_version,
        VERSION,
        theme="fork",
        all_lines=True,
        familiar_data=familiar_data,
        feature=fork_features,
        **selection_options,
    )
    return scoped(selected, difficulty)


def preview(db, subject, evidence_id, corpus_version, cursor=None):
    chosen = selection(db, subject, evidence_id, corpus_version)
    result = present(chosen, cursor)
    if chosen is not None:
        result["source_outcome"] = chosen[0]["outcome"]
    return result


def selections(db, subject, corpus, choices, familiar):
    result = []
    for choice in choices:
        selected = selection(db, subject, choice["evidence_id"], corpus, familiar_data=familiar)
        if selected is None:
            continue
        if selected[0]["provenance"]["evidence_id"] != choice["evidence_id"]:
            raise ValueError("related source differs from selected lesson")
        result.append((choice, selected))
    return result
