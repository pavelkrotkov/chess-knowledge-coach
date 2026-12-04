"""Classify owned material and mate discovery fact consequences."""


def subtype(row, fact):
    payload = fact.get("payload")
    if not isinstance(payload, dict):
        return None
    kind, operation = payload.get("kind"), row["operation"]
    if operation == "prevent":
        return {
            "discovery_material_defense": "discovery_material_prevention",
            "discovery_mate_defense": "discovery_mate_prevention",
        }.get(kind)
    if (operation, kind) != ("execute", "discovered_attack"):
        return None
    proof = payload.get("proof")
    if not isinstance(proof, dict):
        return None
    if proof.get("mate") is False:
        return "discovery_material"
    if proof.get("mate") is not True:
        return None
    double = proof.get("double_check")
    if type(double) is not bool:
        return None
    return {True: "double_mate", False: "discovery_mate"}[double]
