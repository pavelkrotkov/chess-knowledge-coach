"""Validate the existing profile's selected reference, family and window."""

from flask import abort, request


def options():
    reference = request.args.get("reference", "broadcast")
    fork_window = request.args.get("fork_window", "initial")
    proof_kind = request.args.get("proof_kind", "fork")
    if (
        reference not in {"broadcast", "recent"}
        or fork_window not in {"initial", "continuation", "terminal"}
        or (fork_window == "terminal") != (proof_kind == "pawn_endgame")
        or proof_kind
        not in {
            "fork",
            "prevention",
            "protection",
            "capture_pv",
            "defense_pv",
            "mate",
            "mate_defense",
            "forcing_response",
            "pin",
            "pin_prevention",
            "pawn_activity",
            "pawn_endgame",
            "rook_file",
            "major_mate",
            "short_mate",
            "back_rank",
            "created_backrank",
            "anchored_backrank",
            "skewer",
            "skewer_prevention",
            "king_shelter",
            "double_mate",
            "discovery_mate",
            "discovery_material_prevention",
            "discovery_mate_prevention",
            "discovery_material",
            "discovery_opportunity",
        }
    ):
        abort(400)
    return reference, fork_window, proof_kind
