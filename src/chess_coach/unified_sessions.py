"""Start immutable source snapshots without changing legacy puzzle attempts."""

import json

from .curriculum_prerequisite_launch import budget as _diagnostic_budget
from .curriculum_prerequisite_launch import dispatch as _diagnostic_check
from .curriculum_window_unified import check as _window_offer
from .curriculum_window_unified import finish as _window_time
from .curriculum_window_unified import prepare as _capture_budget
from .objective_promotion_admission import admit as admit_promotion
from .opening_context_launch_prepare import check as _opening_check
from .opening_context_launch_prepare import prepare as _opening_prepare
from .related_session_filter import apply_filter
from .unified_corpus_mate import apply as apply_goal
from .unified_corpus_mate import check_existing, validate_goal
from .unified_session_state import now, session_row, view
from .unified_source_current import require_current, snapshot_hash
from .unified_sources import resolve_source


def start(
    db,
    *,
    attempt_id,
    subject,
    source_type,
    version,
    key,
    goal=None,
    training=False,
    item_id=None,
    diagnostic=None,
    window_offer=None,
    opening_token=None,
    opening_window_cursor=None,
    project_root=None,
    plan_cursor=None,
    plan_corpus=None,
    expected_snapshot=None,
    defense_cursor=None,
):
    from .curriculum_capture_due_scope import prepare as prepare_due

    validate_goal(source_type, goal)
    if not all(
        isinstance(v, str) and 0 < len(v) <= 256
        for v in (attempt_id, subject, source_type, version, key)
    ):
        raise ValueError("practice identity is invalid")
    if db.connection.in_transaction:
        raise RuntimeError("cannot start during an existing transaction")
    due_scope = prepare_due(
        db,
        project_root,
        plan_cursor,
        plan_corpus,
        subject,
        source_type,
        version,
        key,
        item_id,
        training,
    )
    opening = _opening_prepare(
        db,
        project_root,
        subject,
        opening_token,
        window_offer,
        opening_window_cursor,
        source_type,
        version,
        key,
        training,
        item_id,
    )
    budget = _diagnostic_budget(db, diagnostic, source_type, goal, training, item_id)
    capture = _capture_budget(db, window_offer, project_root, opening=opening)
    try:
        db.connection.execute("BEGIN IMMEDIATE")
        _opening_check(opening, db, project_root, subject)
        window = _window_offer(
            db,
            window_offer,
            subject,
            source_type,
            version,
            key,
            training,
            item_id,
            project_root=project_root,
            capture_budget=capture,
        )
        _diagnostic_check(db, subject, source_type, version, key, diagnostic, budget)
        from .curriculum_capture_due_scope import validate as validate_due

        validate_due(db, due_scope)
        old = db.connection.execute(
            "SELECT * FROM unified_sessions WHERE attempt_id=?", (attempt_id,)
        ).fetchone()
        if old:
            if (old["subject"], old["source_type"], old["source_version"], old["source_key"]) != (
                subject,
                source_type,
                version,
                key,
            ):
                raise ValueError("attempt ID belongs to another source")
            # An attempt ID remains bound to its original announced goal.
            check_existing(old, goal)
            require_current(db, old)
        else:
            _create(db, attempt_id, subject, source_type, version, key, goal=goal)
        row = session_row(db, attempt_id, subject)
        from .unified_training_enroll import enroll_if_requested

        resumed = enroll_if_requested(
            db,
            row,
            training=training,
            item_id=item_id,
            created=not old,
            goal=goal,
            expected_snapshot=expected_snapshot,
            defense_cursor=defense_cursor,
        )
        result = view(row)
        _opening_check(opening, db, project_root, subject)
        from .curriculum_capture_due_scope import finish as finish_due

        # A worker can publish a certificate while this enrollment is in progress.
        finish_due(db, due_scope)
        _window_time(window, db, capture)
        return _finish(db, result, resumed)
    except BaseException:
        db.connection.rollback()
        raise


def _create(
    db,
    attempt_id,
    subject,
    source_type,
    version,
    key,
    provenance=None,
    provenance_key="related_capture",
    line_filter=None,
    goal=None,
):
    snapshot = resolve_source(db, source_type, version, key, subject=subject)
    apply_goal(db, snapshot, source_type, version, key, goal)
    apply_filter(snapshot, provenance, provenance_key, line_filter)
    if source_type == "public":
        admit_promotion(snapshot)
    if provenance is not None:
        snapshot["provenance"][provenance_key] = provenance
    fingerprint = snapshot_hash(snapshot)
    lines = [line.split() for line in snapshot["lines"]]
    db.connection.execute(
        """INSERT INTO unified_sessions
        (attempt_id,subject,source_type,source_version,source_key,snapshot_hash,prompt_fen,
        learner_color,objective,lines_json,provenance_json,current_fen,candidates_json,next_index,status,started_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0,\u0027active\u0027,?)""",
        (
            attempt_id,
            subject,
            source_type,
            version,
            key,
            fingerprint,
            snapshot["prompt_fen"],
            snapshot["learner_color"],
            snapshot["objective"],
            json.dumps(lines),
            json.dumps(snapshot["provenance"], sort_keys=True),
            snapshot["prompt_fen"],
            json.dumps(list(range(len(lines)))),
            now(),
        ),
    )


def _finish(db, result, resumed):
    if resumed:
        # Discard the provisional session and any incidental revision changes.
        db.connection.rollback()
        return resumed
    db.connection.commit()
    return result
