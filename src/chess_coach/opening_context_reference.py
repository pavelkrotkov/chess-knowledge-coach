"""Project checked public references without inventing worked material."""


def _status(target, hit):
    if (
        target["status"] == "reviewed"
        and target["public"]["status"] == "matched"
        and hit["coverage_complete"]
    ):
        return "supported"
    return "provisional"


def referenced_examples(targets, descriptions):
    for target, result in zip(targets, descriptions, strict=True):
        hits = target.get("public", {}).get("families", [])
        if result["material"] is not None or not hits:
            continue
        if target["status"] not in {"reviewed", "provisional"} or target["miss_games"] < 2:
            continue
        hit = hits[0]
        result["material"] = {
            "kind": "referenced_public_example",
            "family": hit["family"],
            "window": hit["window"],
            "reference": hit["source"],
            "coverage_complete": hit["coverage_complete"],
            "worked_details": "unavailable",
        }
        result["status"] = _status(target, hit)
    return descriptions
