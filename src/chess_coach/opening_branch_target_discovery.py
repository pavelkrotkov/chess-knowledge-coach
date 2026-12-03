"""Exact material and mate discovery consequences and defenses."""


def _discovery(example, subtype):
    if subtype == "discovery_material":
        return any(
            isinstance(item, dict) and item.get("mate") is False and item.get("minimum_gain") == 3
            for item in example.get("certificates", [])
        )
    double = subtype == "double_mate"
    return any(_mate(answer, double) for answer in example.get("alternatives", []))


def _mate(answer, double):
    if not isinstance(answer, dict):
        return False
    if (answer.get("status"), answer.get("reason")) != ("correct", "immediate_checkmate"):
        return False
    return any(
        isinstance(item, dict) and item.get("mate") is True and item.get("double_check") is double
        for item in answer.get("discoveries", [])
    )


def _defense(example, subtype):
    certificate = example.get("certificate")
    if not isinstance(certificate, dict):
        return False
    expected = {
        "discovery_material_prevention": "discovery_material_success",
        "discovery_mate_prevention": "discovery_mate_success",
    }.get(subtype)
    return (certificate.get("kind"), certificate.get("outcome")) == (expected, "success")


def matches(target, kind, example):
    if kind != target.get("subtype"):
        return False
    if target["operation"] == "execute":
        return _discovery(example, kind)
    if target["operation"] == "prevent":
        return _defense(example, kind)
    return False
