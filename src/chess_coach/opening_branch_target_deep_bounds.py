"""Bound the exact deep-attempt rows consumed by a source marker."""

from .deep_selection_source import learner_key
from .opening_branch_target_analysis_bounds import MAX_FIELD, MAX_TOTAL, _length, _run
from .opening_queue_files import MAX_BYTES


def _deep(db, row):
    fields = (
        "s.input_fingerprint",
        "s.selector_version",
        "j.config_fingerprint",
        "j.config_json",
        "a.comparison",
        "a.best_work_json",
        "a.played_work_json",
    )
    limits = (MAX_FIELD, MAX_FIELD, MAX_FIELD, MAX_BYTES, MAX_FIELD, MAX_BYTES, MAX_BYTES)
    too_large = " OR ".join(
        f"{_length(field, limit)}>{limit}" for field, limit in zip(fields, limits, strict=True)
    )
    found = db.connection.execute(
        "SELECT j.status,a.status,a.analysis_run_id,a.id,(" + too_large + ") "
        "FROM deep_selection_current c JOIN deep_selection_runs s ON s.id=c.selection_id "
        "LEFT JOIN deep_analysis_current dc ON dc.selection_id=s.id AND dc.position_id=? "
        "LEFT JOIN deep_analysis_jobs j ON j.id=dc.job_id "
        "LEFT JOIN deep_analysis_attempts a ON a.id=(SELECT id FROM deep_analysis_attempts "
        "WHERE job_id=j.id ORDER BY attempt_number DESC LIMIT 1) "
        "WHERE c.game_id=? AND c.learner_key=?",
        (row["position_id"], row["game_id"], learner_key(row["subject"])),
    ).fetchone()
    if found is None:
        return True
    if found[4]:
        return False
    if not set(found[:2]) <= {"complete", "insufficient"}:
        return True
    if found[2] is None:
        return True
    alternatives = db.connection.execute(
        "SELECT count(*),coalesce(sum("
        + _length("line_json", MAX_BYTES)
        + "),0),coalesce(max("
        + _length("line_json", MAX_BYTES)
        + "),0) "
        "FROM deep_analysis_alternatives WHERE attempt_id=?",
        (found[3],),
    ).fetchone()
    limits_ok = all(
        (
            alternatives[0] <= 3,
            alternatives[1] <= MAX_TOTAL,
            alternatives[2] <= MAX_BYTES,
        )
    )
    return limits_ok and _run(db, found[2], row["game_id"], row["position_id"], 2)
