"""Validate the actual quiet anchor and exact named skewer continuation."""

from .skewer_prevention_branches import branches
from .skewer_prevention_geometry import quiet
from .skewer_prevention_geometry import threat as checking_threat


def anchor_proof(board, request, attacker, king, target, check):
    anchored = quiet(board, request, king)
    if anchored is None:
        return None
    anchor, after_anchor = anchored
    check()
    found = checking_threat(after_anchor, request, attacker, target)
    if found is None:
        return None
    threat, after, piece = found
    replies = branches(after_anchor, after, threat.to_square, target, piece, check)
    if replies is None:
        return None
    check()
    return board.san(anchor), after_anchor.san(threat), replies
