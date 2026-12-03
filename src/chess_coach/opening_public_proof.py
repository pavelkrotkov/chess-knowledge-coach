"""Prepare or read an immutable bounded public opening capture comparison."""

import time

from .fact_fingerprint import canonical, digest
from .opening_public_capture_pv_current import verify as verify_capture_pv
from .opening_public_capture_pv_session import prepare_selected as prepare_capture_pv
from .opening_public_proof_current import confirm
from .opening_public_proof_files import publish
from .opening_public_proof_read import view
from .opening_public_proof_request import normalize
from .opening_public_proof_source import PROOF_SECONDS, SECONDS, binding
from .opening_public_proof_specialized import select as select_specialized
from .opening_public_proof_window import evaluate, select
from .opening_queue_binding import ENGINE
from .opening_queue_files import MAX_BYTES
from .opening_recent_capacity import check as capacity
from .style_schedule_budget import history_budget
from .tactical_study_path import planning

PUBLICATION_WORKING = MAX_BYTES + 16 * 1024


def prepare(
    db,
    root,
    subject,
    game_id,
    position_id,
    alternative,
    *,
    forks=False,
    fork_window="initial",
    prevent=False,
    protection=False,
    capture_pv=False,
    defense_pv=False,
    mate=False,
    short_mate=False,
    back_rank=False,
    skewer=False,
    double_mate=False,
    discovery_material=False,
    discovery_opportunity=False,
    created_backrank=False,
    anchored_backrank=False,
    pin=False,
    pawn_activity=False,
    major_mate=False,
    rook_file=False,
    pawn_endgame=False,
    mate_defense=False,
    forcing_response=False,
    discovery_mate=False,
    pin_prevention=False,
    skewer_prevention=False,
    discovery_material_prevention=False,
    discovery_mate_prevention=False,
    king_shelter=False,
):
    kind = normalize(
        forks,
        prevent,
        protection,
        capture_pv,
        defense_pv,
        mate,
        "initial"
        if any(
            (
                mate_defense,
                forcing_response,
                discovery_mate,
                pin_prevention,
                skewer_prevention,
                discovery_material_prevention,
                discovery_mate_prevention,
                king_shelter,
            )
        )
        else fork_window,
        short_mate=short_mate,
        back_rank=back_rank,
        skewer=skewer,
        double_mate=double_mate,
        discovery_material=discovery_material,
        discovery_opportunity=discovery_opportunity,
        created_backrank=created_backrank,
        anchored_backrank=anchored_backrank,
        pin=pin,
        pawn_activity=pawn_activity,
        major_mate=major_mate,
        rook_file=rook_file,
        pawn_endgame=pawn_endgame,
    )
    kind = select_specialized(
        kind,
        fork_window,
        mate=mate_defense,
        forcing=forcing_response,
        discovery=discovery_mate,
        pin=pin_prevention,
        skewer=skewer_prevention,
        material_defense=discovery_material_prevention,
        mate_defense=discovery_mate_prevention,
        shelter=king_shelter,
    )
    pv_mode = kind in {"capture_pv", "defense_pv"}
    start = time.monotonic()
    deadline = start + SECONDS
    directory, _ = planning(root, subject)
    capacity(root, directory, working=PUBLICATION_WORKING)
    version = db.connection.execute("PRAGMA data_version").fetchone()[0]
    db.connection.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
    try:
        with history_budget(deadline=deadline):
            identity, index = binding(
                db, root, subject, game_id, position_id, alternative, deadline
            )
        base = identity
        if pv_mode:
            identity, result, sample = prepare_capture_pv(
                db.path,
                ENGINE,
                index,
                base,
                start,
                deadline,
                kind=kind,
                window=fork_window,
            )
            full = later_sample = None
        else:
            identity, full = select(base, root, subject, deadline, kind, fork_window)
            result, sample, later_sample = evaluate(
                index, base, identity, full, start, start + PROOF_SECONDS
            )
        payload = {
            "version": identity["version"],
            "binding": identity,
            "sample": sample,
            "branches": result,
        }
        if later_sample is not None:
            payload["fork_sample"] = later_sample
        capacity(root, directory, working=PUBLICATION_WORKING)

        def recheck():
            # The source can change during record checks, so confirm it last.
            if kind == "pawn_endgame":
                from .pawn_tables import verified_manifest

                if verified_manifest() is None:
                    raise ValueError("pawn proof resources changed")
            if pv_mode:
                verify_capture_pv(index, identity, result, deadline)
            confirm(
                db,
                root,
                subject,
                game_id,
                position_id,
                alternative,
                deadline,
                base,
                index,
                full,
                version,
            )

        publish(directory, digest(canonical(identity)), payload, recheck)
        return view(payload)
    finally:
        db.connection.set_progress_handler(None, 0)
