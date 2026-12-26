"""Invalidate derived current views while preserving all historical records."""

from .db import Database
from .evidence_review_effects import uses_defense
from .fork_defense_contract import MAPPER


def supersede_mapping(db: Database, run_id: int) -> None:
    run = db.connection.execute(
        "SELECT producer FROM mapping_runs WHERE id=? AND status='active'", (run_id,)
    ).fetchone()
    if run is None:
        return
    _invalidate_mastery(db, run_id, run["producer"] == MAPPER and not db.compat32)
    db.connection.execute(
        """UPDATE evidence_fact_links SET active = 0 WHERE evidence_id IN
        (SELECT id FROM evidence_mappings WHERE mapping_run_id = ?)""",
        (run_id,),
    )
    db.connection.execute("UPDATE mapping_runs SET status = 'superseded' WHERE id = ?", (run_id,))


def _invalidate_mastery(db: Database, run_id: int, defense: bool) -> None:
    # mapping_run_id has no index. Include possible training sources in the
    # same pass as direct evidence, before retiring the mapping or its links.
    rows = db.connection.execute(
        """SELECT id, subject, skill, operation, human_validated FROM evidence_mappings
        WHERE mapping_run_id=? AND (human_validated=1 OR
            (? AND skill='fork' AND operation='prevent' AND human_validated=0))""",
        (run_id, defense),
    )
    keys = {
        (row["subject"], row["skill"], row["operation"])
        for row in rows
        if row["human_validated"] or uses_defense(db, _identity_row(db, row["id"]))
    }
    db.connection.executemany(
        "UPDATE mastery_states SET is_stale=1 WHERE subject=? AND skill=? AND operation=?",
        keys,
    )


def _identity_row(db, evidence_id):
    # Direct evidence and legacy databases never need a review lookup.
    return db.connection.execute(
        """SELECT e.id,e.subject,e.position_id,e.skill,e.operation,e.outcome,
        e.mapper_version,e.mapping_run_id,e.human_validated,
        r.producer AS mapping_producer,r.status AS run_status,
        (SELECT decision FROM evidence_review_events WHERE evidence_id=e.id
         ORDER BY id DESC LIMIT 1) AS review_decision
        FROM evidence_mappings e JOIN mapping_runs r ON r.id=e.mapping_run_id
        WHERE e.id=?""",
        (evidence_id,),
    ).fetchone()


def supersede_detector_mappings(db: Database, detector_run_id: int) -> None:
    rows = db.connection.execute(
        """SELECT DISTINCT m.id FROM mapping_runs m
        JOIN evidence_mappings e ON e.mapping_run_id = m.id
        JOIN evidence_fact_links l ON l.evidence_id = e.id
        JOIN detector_facts f ON f.id = l.fact_id
        WHERE f.run_id = ? AND m.status = 'active'""",
        (detector_run_id,),
    ).fetchall()
    for row in rows:
        supersede_mapping(db, row["id"])
