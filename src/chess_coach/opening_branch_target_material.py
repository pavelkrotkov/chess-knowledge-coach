"""Named capture and protection facts and checked public consequences."""


def _capture(target, value, branch):
    example = value.get("branches", {}).get(branch, {}).get("example")
    if not isinstance(example, dict):
        return False
    proof = example.get("proof")
    return (
        target["subtype"] == "material_capture"
        and isinstance(proof, dict)
        and proof.get("status") == "correct"
        and proof.get("reason") == "bounded_capture_proved"
        and proof.get("proven_gain_floor") == 3
    )


def _protection(target, value, branch):
    example = value.get("branches", {}).get(branch, {}).get("example")
    return (
        isinstance(example, dict)
        and target["subtype"] == "material_protection"
        and example.get("target_piece") in {"knight", "bishop", "rook", "queen"}
        and example.get("proof", {}).get("status") == "correct"
    )


def subtype(row, fact, _item):
    payload = fact.get("payload")
    if not isinstance(payload, dict):
        return None
    kind = payload.get("kind")
    pair = row["skill"], row["operation"], kind
    if pair not in {
        ("hanging_piece", "prevent", "material_protection"),
        ("hanging_piece", "execute", "material_capture"),
    }:
        return None
    piece = payload.get("target_piece")
    return kind if piece in {"knight", "bishop", "rook", "queen"} else None
