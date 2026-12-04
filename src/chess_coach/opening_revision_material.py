"""Describe checked worked examples without running a proof on a read."""

from .opening_fork_nomination_source import _witness
from .opening_public_proof_view import requested, view
from .opening_revision_pin_material import pin


def worked(session, target, hit, branch):
    kind, window = hit["family"], hit["window"]
    raw, legacy = session.read(kind, window)
    if not isinstance(raw, dict):
        return None
    value = requested(view(raw, legacy), window, kind)
    if kind == "fork":
        return _fork(session, value, branch)
    if kind == "pin_prevention":
        material = pin(value, target, branch)
        if material is not None:
            material["coverage_complete"] = hit["coverage_complete"]
        return material
    return None


def _fork(session, value, branch):
    witness = _witness(value, session.identity["color"], session.alternative, branch=branch)
    if witness is None:
        return None
    example, proof = witness["example"], witness["example"]["proof"]
    branches = proof.get("branches")
    if not isinstance(branches, list) or not branches or proof.get("minimum_gain") != 3:
        return None
    first = branches[0]
    return {
        "kind": "fork",
        "move": example["candidate_san"],
        "targets": proof["targets"],
        "reply": first["reply_san"],
        "continuation": first["capture_san"],
        "consequence": "at least three pawns in the bounded immediate-reply proof",
        "source": example["source"],
        "ply": example["ply"],
        "history_sha256": example["history_sha256"],
        "license": witness["reference"]["license"],
        "license_url": witness["reference"]["license_url"],
        "coverage_complete": witness["coverage_complete"],
        "detail": witness,
    }
