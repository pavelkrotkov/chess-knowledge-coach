"""Select the right existing proof binding and reject unrelated legacy data."""

from .opening_public_capture_pv_policy import selected as selected_capture
from .opening_public_defense_pv_policy import selected as selected_defense
from .opening_public_proof_current import selected
from .opening_public_protection_policy import selected as selected_protection


def select(directory, identity, root, subject, deadline, window, kind):
    selectors = {
        "defense_pv": selected_defense,
        "capture_pv": selected_capture,
        "protection": selected_protection,
    }
    selector = selectors.get(kind)
    if selector is not None:
        return selector(directory, identity, window)
    return selected(directory, identity, root, subject, deadline, window, kind=kind)


def qualified(kind, value, full):
    families = {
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
    return kind not in families or (full is not None and kind in value["binding"]["policy"])
