"""Bound recurrence metadata and linked-fact bytes before materialization."""

from .learner_identity import normalize_identity

MAX_FIELD = 1024


def _text(table, column, name):
    field = f"{table}.{column}"
    return (
        f"CASE WHEN length(substr(CAST({field} AS BLOB),1,{MAX_FIELD + 1})) <= {MAX_FIELD} "
        f"THEN {field} END AS {name}"
    )


def rows(db, learner, pair, games, limit, *, max_games=8):
    if max_games not in (8, 100) or not 1 <= len(games) <= max_games or not 1 <= limit <= 299:
        raise ValueError("target row scope unavailable")
    strings = (
        ("e", "skill", "skill"),
        ("e", "operation", "operation"),
        ("e", "outcome", "outcome"),
        ("e", "subject", "subject"),
        ("e", "observation_at", "observation_at"),
        ("e", "mapper_version", "mapper_version"),
        ("e", "source_provenance", "source_provenance"),
        ("r", "status", "mapping_status"),
        ("r", "producer", "mapping_producer"),
        ("r", "subject", "mapping_subject"),
        ("r", "operation", "mapping_operation"),
        ("r", "mapper_version", "run_mapper_version"),
        ("r", "scope_key", "mapping_scope"),
        ("v", "decision", "review_decision"),
        ("v", "actor", "review_actor"),
    )
    columns = ",".join(_text(*entry) for entry in strings)
    checks = [
        f"({table}.{column} IS NULL OR length(substr(CAST({table}.{column} AS BLOB),1,{MAX_FIELD + 1})) <= {MAX_FIELD})"
        for table, column, _name in strings
    ]
    bounded = " AND ".join(checks)
    placeholders = ",".join("?" for _ in games)
    query = f"""SELECT e.id,e.position_id,e.mapping_run_id,e.human_validated,p.game_id,p.ply,
        r.position_id AS mapping_position,({bounded}) AS fields_bounded,{columns}
        FROM evidence_mappings e INDEXED BY idx_curriculum_evidence
        LEFT JOIN positions p ON p.id=e.position_id
        LEFT JOIN mapping_runs r ON r.id=e.mapping_run_id
        LEFT JOIN evidence_review_events v ON v.id=(SELECT id FROM evidence_review_events
            WHERE evidence_id=e.id ORDER BY id DESC LIMIT 1)
        WHERE e.subject=? AND e.skill=? AND e.operation=? AND e.id<? AND p.game_id IN ({placeholders})
        ORDER BY e.id DESC LIMIT ?"""
    subject = normalize_identity(learner)
    if subject is None:
        raise ValueError("target learner unavailable")
    result = db.connection.execute(
        query, (subject, *pair, (1 << 63) - 1, *games, limit + 1)
    ).fetchall()
    return result[:limit], len(result) > limit
