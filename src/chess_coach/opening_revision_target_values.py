"""Project owned target status and checked worked public material."""

from .opening_revision_material import worked


def _material(session, target, branch):
    for hit in target.get("public", {}).get("families", []):
        result = worked(session, target, hit, branch)
        if result is not None:
            return result
    return None


def describe(session, targets, branch):
    result = []
    for target in targets:
        material = _material(session, target, branch)
        eligible = (
            target["status"] in {"reviewed", "provisional"}
            and target["miss_games"] >= 2
            and material is not None
        )
        status = "unknown"
        if eligible:
            status = (
                "supported"
                if target["status"] == "reviewed"
                and target["public"]["status"] == "matched"
                and material["coverage_complete"]
                else "provisional"
            )
        result.append(
            {
                "skill": target["skill"],
                "operation": target["operation"],
                "origin": target["origin"],
                "subtype": target["subtype"],
                "priority": target["priority"],
                "review": target["status"],
                "miss_games": target["miss_games"],
                "status": status,
                "public": target.get(
                    "public", {"status": "unavailable_or_unmapped", "families": []}
                ),
                "material": material,
            }
        )
    return result
