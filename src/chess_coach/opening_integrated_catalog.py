"""The finite reviewed public evidence selectors and their supported windows."""

INITIAL_ONLY = {"protection", "capture_pv", "defense_pv", "pawn_activity", "rook_file"}


def windows(kind):
    if kind == "pawn_endgame":
        return ("terminal",)
    if kind in INITIAL_ONLY:
        return ("initial",)
    return ("initial", "continuation")
