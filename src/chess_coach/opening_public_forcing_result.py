"""Identify independently verified same-root response contrasts."""

from .opening_public_forcing_mate_replay import replay


def _safe(row):
    return (
        row["mate"].get("reason") == "no_immediate_checkmate_reply"
        and row["mate"].get("status") == "correct"
        and row["protection"].get("reason") == "no_profitable_immediate_capture"
        and row["protection"].get("status") == "correct"
    )


def _contrast(safe, row, mate):
    if mate is None:
        return None
    selected = next((item for item in safe if item["uci"] != row["uci"]), None)
    if selected is None:
        return None
    return {
        "safe_uci": selected["uci"],
        "unsafe_uci": row["uci"],
        "mate_reply": mate,
        "origin": "unknown",
    }


def composed(board, matrix):
    if matrix["target"] is None or not matrix["attacks"]:
        return None
    rows = matrix["rows"]
    safe = [row for row in rows if _safe(row)]
    for row in rows:
        proof = _contrast(safe, row, replay(board, row))
        if proof is not None:
            return proof
    return None
