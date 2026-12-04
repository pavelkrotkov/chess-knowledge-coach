"""Assemble independent owned and public observations without a ranking."""

from .opening_integrated_catalog import windows
from .opening_integrated_owned import owned
from .opening_integrated_public_summary import summary
from .opening_integrated_rows import family
from .opening_profile_cli_args import PROOF_KINDS


def _families(session):
    result = []
    for kind in PROOF_KINDS:
        for window in windows(kind):
            value, legacy = session.read(kind, window)
            if kind == "fork" and window == "initial":
                result.append(family("capture", window, legacy or value))
            result.append(family(kind, window, value))
    return result


def assemble(session, projection, decision, played, candidate):
    source = session.identity["source"]
    return {
        "version": "integrated-opening-profile-v1",
        "decision": {
            "color": session.identity["color"],
            "ply": session.identity["ply"],
            "history_fingerprint": source["history_fingerprint"],
            "parent": source["parent"],
            "candidate_child": source["child"],
            "played": source["played"],
            "candidate": source["alternative"],
            "occurrence": "exact owned position and full history",
            "transpositions": "source occurrences retain distinct original histories; equality is not inferred",
            "control": session.identity["control"],
        },
        "owned": owned(projection),
        "public": {
            "reference": session.identity["reference"],
            "index_sha256": session.identity["index_sha256"],
            "transform": session.identity["transform"],
            "full_index_sha256": session.full[1] if session.full is not None else None,
            "played": summary(played),
            "candidate": summary(candidate),
        },
        "families": _families(session),
        "relationship": "Independent source games and owned choices; cross-family overlap is unknown unless a shared context is shown.",
    }
