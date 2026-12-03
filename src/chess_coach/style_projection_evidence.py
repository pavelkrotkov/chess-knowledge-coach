"""Fingerprint the selected material-protection source and its review lineage."""

from .learner_identity import normalize_identity
from .material_policy import MAPPER


def _detector(source, detector):
    source.query(
        "detector-run",
        """SELECT id,producer,position_id,detector_version,input_json,input_hash,output_hash,
        produced_at,status,supersedes_run_id FROM detector_runs WHERE id=?""",
        (detector,),
    )
    source.query(
        "detector-resolved",
        """SELECT id,producer,position_id,detector_version,input_json,input_hash,output_hash,
        produced_at,status,supersedes_run_id FROM detector_runs_read WHERE id=?""",
        (detector,),
    )
    source.query(
        "detector-input-edge",
        """SELECT d.id,di.input_hash,di.input_json FROM detector_runs d
        LEFT JOIN detector_inputs di ON d.input_json='' AND di.input_hash=
        CASE WHEN typeof(d.input_hash)='blob' THEN lower(hex(d.input_hash)) ELSE d.input_hash END
        WHERE d.id=?""",
        (detector,),
    )


def _facts(source, evidence):
    links = source.query(
        "evidence-links",
        """SELECT evidence_id,fact_id,subject,skill,operation,active FROM evidence_fact_links
        WHERE evidence_id=? ORDER BY fact_id LIMIT 50001""",
        (evidence,),
    )
    for link in links:
        facts = source.query(
            "detector-fact",
            """SELECT id,position_id,detector_version,fact_type,payload_json,run_id,fact_key,
            produced_at FROM detector_facts WHERE id=?""",
            (link[1],),
        )
        if facts and facts[0][5] is not None:
            _detector(source, facts[0][5])


def _evidence(source, evidence):
    rows = source.query(
        "evidence",
        """SELECT id,position_id,skill,operation,outcome,confidence,source_facts_json,
        mapper_version,human_validated,context_json,subject,observation_at,created_at,
        mapping_run_id,source_provenance,legacy_validated FROM evidence_mappings WHERE id=?""",
        (evidence,),
    )
    source.query(
        "evidence-reviews",
        """SELECT id,evidence_id,decision,actor,rationale,reviewed_at FROM evidence_review_events
        WHERE evidence_id=? ORDER BY id LIMIT 50001""",
        (evidence,),
    )
    if rows and rows[0][13] is not None:
        source.query(
            "mapping-run",
            """SELECT id,producer,position_id,subject,operation,scope_key,mapper_version,
            input_json,input_hash,output_hash,created_at,status,supersedes_run_id
            FROM mapping_runs WHERE id=?""",
            (rows[0][13],),
        )
    _facts(source, evidence)


def evidence(source, learner, positions):
    subject = normalize_identity(learner)
    for position in sorted(positions):
        rows = source.query(
            "protection-candidates",
            """SELECT e.id,e.position_id FROM evidence_mappings e
            JOIN mapping_runs r ON r.id=e.mapping_run_id
            WHERE e.position_id=? AND e.subject=? AND r.producer=? AND r.status='active'
            AND e.skill='hanging_piece' AND e.operation='prevent' ORDER BY e.id DESC LIMIT 2""",
            (position, subject, MAPPER),
        )
        for row in rows:
            _evidence(source, row[0])
