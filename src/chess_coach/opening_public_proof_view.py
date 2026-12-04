"""Present immutable public preparation results."""


def view(payload, legacy=None):
    result = {
        "version": payload["version"],
        "status": "prepared",
        "reference": payload["binding"]["reference"],
        "sample": payload["sample"],
        "branches": payload["branches"],
    }
    if "fork" in payload["binding"]["policy"]:
        result["fork_policy"] = payload["binding"]["policy"]["fork"]
    policy = payload["binding"]["policy"]
    for key, label in (
        ("prevention", "prevention"),
        ("protection", "protection"),
        ("defense_pv", "defense"),
        ("mate", "mate"),
        ("mate_defense", "mate_defense"),
        ("forcing_response", "forcing_response"),
        ("pin", "pin"),
        ("pin_prevention", "pin_prevention"),
        ("pawn_activity", "pawn_activity"),
        ("pawn_endgame", "pawn_endgame"),
        ("rook_file", "rook_file"),
        ("major_mate", "major_mate"),
        ("short_mate", "short_mate"),
        ("back_rank", "back_rank"),
        ("created_backrank", "created_backrank"),
        ("anchored_backrank", "anchored_backrank"),
        ("skewer", "skewer"),
        ("skewer_prevention", "skewer_prevention"),
        ("king_shelter", "king_shelter"),
        ("double_mate", "double_mate"),
        ("discovery_mate", "discovery_mate"),
        ("discovery_material_prevention", "discovery_material_prevention"),
        ("discovery_mate_prevention", "discovery_mate_prevention"),
        ("discovery_material", "discovery_material"),
        ("discovery_opportunity", "discovery_opportunity"),
    ):
        if key in policy:
            result[f"{label}_policy"] = {
                **policy[key],
                "proof_seconds": policy["proof_seconds"],
                "shared_seconds": policy["shared_seconds"],
            }
    if "fork_sample" in payload:
        result["fork_sample"] = payload["fork_sample"]
    if legacy is not None:
        result["legacy_capture"] = legacy["branches"]
    return result


def requested(result, window, kind):
    result["fork_window"] = window
    result["proof_kind"] = kind
    if kind in {
        "protection",
        "prevention",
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
    }:
        result[f"{kind}_status"] = "prepared" if f"{kind}_policy" in result else "unavailable"
    return result
