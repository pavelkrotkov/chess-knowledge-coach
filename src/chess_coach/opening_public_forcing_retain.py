"""Retain the first verified response witnesses with shared context."""

from .fact_fingerprint import canonical, digest
from .opening_public_forcing_categories import categories
from .opening_public_forcing_result import composed
from .opening_public_mate_policy import check


def identity(value):
    return digest(canonical([value["record_hash"], value["ply"]]))


def _first(result, board, matrix):
    return result["single"] is None and (matrix["target"] is not None or board.is_check())


def retain(result, value, board, matrix, deadline):
    found = categories(board, matrix)
    value["composed"] = None
    key = identity(value)
    if _first(result, board, matrix):
        result["single"] = key
        result["contexts"][key] = value
    for name, selected in found.items():
        if name not in result["categories"]:
            result["categories"][name] = {"context": key, "uci": selected["uci"]}
            result["contexts"][key] = value
    if matrix["interrupted"]:
        return None
    proof = composed(board, matrix)
    check(deadline)
    if proof and result["example"] is None:
        value["composed"] = proof
        result["example"] = key
        result["contexts"][key] = value
        result["supported"] = 1
    return proof
