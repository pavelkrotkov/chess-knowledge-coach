"""Assemble bounded targets with separate game, review and source counts."""

from .recurrence_counts import counts


def summarize(groups, nominal):
    targets = []
    for (skill, operation, detail, subtype), items in groups.items():
        values = counts(items)
        origin = detail
        targets.append(
            {
                "skill": skill,
                "operation": operation,
                "origin": origin,
                "subtype": subtype,
                "status": (
                    "insufficient"
                    if values["miss_games"] < 2
                    else "provisional"
                    if values["review"].get("unreviewed")
                    else "reviewed"
                ),
                "priority": None,
                "nominal_control": nominal,
                **values,
                "observations": [
                    {
                        key: item[key]
                        for key in (
                            "id",
                            "game_id",
                            "position_id",
                            "ply",
                            "review",
                            "currentness",
                            "outcome",
                            "family",
                            "version",
                            "mapping_run_id",
                            "mapper_version",
                            "fact_id",
                            "detector_run_id",
                            "fact_sha256",
                        )
                    }
                    for item in items
                ],
            }
        )
    return targets
