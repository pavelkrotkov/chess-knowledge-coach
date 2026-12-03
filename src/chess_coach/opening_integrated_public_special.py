"""Retain family-specific non-engine checks for already prepared artifacts."""

from .opening_public_capture_pv_current import verify as verify_pv
from .opening_public_capture_pv_policy import policy as capture_policy
from .opening_public_defense_pv_policy import policy as defense_policy


def special(session, kind, value):
    if kind == "pawn_endgame":
        from .pawn_tables import verified_manifest

        if verified_manifest() is None:
            raise ValueError("pawn manifest unavailable")
    policies = {"capture_pv": capture_policy, "defense_pv": defense_policy}
    if kind in policies:
        verify_pv(
            session.index, policies[kind](session.identity), value["branches"], session.deadline
        )
