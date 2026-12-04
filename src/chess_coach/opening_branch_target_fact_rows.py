"""Bound linked-fact and saved-evidence bytes before decoding."""

from .opening_queue_files import MAX_BYTES
from .recurrence_sources import linked_fact

MAX_FIELD = 1024


def fact(db, row):
    entries = db.connection.execute(
        """SELECT length(substr(CAST(f.payload_json AS BLOB),1,?)),
        length(substr(CAST(d.input_json AS BLOB),1,?)),
        length(substr(CAST(d.input_hash AS BLOB),1,?)),
        length(substr(CAST(d.output_hash AS BLOB),1,?)),
        length(substr(CAST(f.fact_type AS BLOB),1,?)),
        length(substr(CAST(f.detector_version AS BLOB),1,?)),
        length(substr(CAST(d.producer AS BLOB),1,?)),
        length(substr(CAST(f.produced_at AS BLOB),1,?)),
        length(substr(CAST(d.detector_version AS BLOB),1,?)),
        length(substr(CAST(d.status AS BLOB),1,?))
        FROM evidence_fact_links l JOIN detector_facts f ON f.id=l.fact_id
        LEFT JOIN detector_runs d ON d.id=f.run_id WHERE l.evidence_id=? LIMIT 2""",
        (
            MAX_BYTES + 1,
            MAX_BYTES + 1,
            MAX_BYTES + 1,
            MAX_BYTES + 1,
            MAX_FIELD + 1,
            MAX_FIELD + 1,
            MAX_FIELD + 1,
            MAX_FIELD + 1,
            MAX_FIELD + 1,
            MAX_FIELD + 1,
            row["id"],
        ),
    ).fetchall()
    if len(entries) != 1:
        return None
    limits = (
        MAX_BYTES,
        MAX_BYTES,
        MAX_BYTES,
        MAX_BYTES,
        MAX_FIELD,
        MAX_FIELD,
        MAX_FIELD,
        MAX_FIELD,
        MAX_FIELD,
        MAX_FIELD,
    )
    if any(
        value is None or value > maximum for value, maximum in zip(entries[0], limits, strict=True)
    ):
        return None
    return linked_fact(db, row)


def summary_bounded(db, evidence_id):
    row = db.connection.execute(
        """SELECT length(substr(CAST(e.context_json AS BLOB),1,?)),
        length(substr(CAST(e.source_facts_json AS BLOB),1,?)),
        length(substr(CAST(v.rationale AS BLOB),1,?)),
        length(substr(CAST(e.created_at AS BLOB),1,?)),
        length(substr(CAST(v.reviewed_at AS BLOB),1,?))
        FROM evidence_mappings e LEFT JOIN evidence_review_events v ON v.id=(
            SELECT id FROM evidence_review_events WHERE evidence_id=e.id ORDER BY id DESC LIMIT 1
        ) WHERE e.id=?""",
        (MAX_BYTES + 1, MAX_BYTES + 1, MAX_BYTES + 1, MAX_FIELD + 1, MAX_FIELD + 1, evidence_id),
    ).fetchone()
    if row is None:
        return False
    limits = (MAX_BYTES, MAX_BYTES, MAX_BYTES, MAX_FIELD, MAX_FIELD)
    return all(
        value is None or value <= maximum for value, maximum in zip(row, limits, strict=True)
    )
