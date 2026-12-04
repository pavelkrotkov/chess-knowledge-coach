"""Assemble the unchanged private opening-profile read shape."""


def assemble(reference, decision, played, alternative, prepared):
    result = {
        "reference": reference,
        "decision_ply": decision["ply"],
        "color": decision["color"],
        "played": played,
        "alternative": alternative,
    }
    if reference == "recent":
        result["public_preparation"] = prepared
    return result
