"""Bound all saved mate proof rows that a currentness read can select."""

from .back_rank_contract import FACT_TYPE as BACKRANK_FACT
from .back_rank_contract import PRODUCER as BACKRANK_PRODUCER
from .back_rank_contract import VERSION as BACKRANK_VERSION
from .mate_contract import PRODUCER as MATE_PRODUCER
from .mate_contract import VERSION as MATE_VERSION
from .opening_queue_files import MAX_BYTES


def bounded(db, position_id):
    fields = ("d.input_json", "d.input_hash", "d.output_hash", "f.fact_key", "f.payload_json")
    tests = " OR ".join(
        f"length(substr(CAST({field} AS BLOB),1,{MAX_BYTES + 1}))>{MAX_BYTES}" for field in fields
    )
    row = db.connection.execute(
        "SELECT 1 FROM detector_runs d JOIN detector_facts f ON f.run_id=d.id "
        "WHERE d.position_id=? AND d.status='active' AND "
        "((d.producer=? AND d.detector_version=? AND f.fact_type=?) OR "
        "(d.producer=? AND d.detector_version=? AND f.fact_type=?)) AND (" + tests + ") LIMIT 1",
        (
            position_id,
            MATE_PRODUCER,
            MATE_VERSION,
            "bounded_mate",
            BACKRANK_PRODUCER,
            BACKRANK_VERSION,
            BACKRANK_FACT,
        ),
    ).fetchone()
    return row is None
