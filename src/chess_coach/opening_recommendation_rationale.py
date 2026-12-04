"""Project checked recommendation evidence."""


def _fields(value, names):
    return {name: value[name] for name in names if name in value}


def _target(value):
    names = (
        "skill",
        "operation",
        "origin",
        "subtype",
        "priority",
        "review",
        "miss_games",
        "status",
    )
    result = _fields(value, names)
    material = value.get("material")
    if material is not None:
        result["material"] = _fields(
            material,
            (
                "kind",
                "move",
                "bad_move",
                "targets",
                "reply",
                "continuation",
                "consequence",
                "source",
                "ply",
                "history_sha256",
                "license",
                "license_url",
                "coverage_complete",
            ),
        )
    public = value.get("public", {})
    result["public"] = {"status": public.get("status"), "families": public.get("families", [])}
    return result


def _preparation(value):
    result = _fields(value, ("version", "binding", "status", "reason"))
    history = value.get("history")
    if isinstance(history, dict):
        result["history"] = _fields(
            history,
            (
                "status",
                "checked_games",
                "skipped_games",
                "sample_binding",
                "time_projection",
                "limits",
                "uncertainty",
                "not_seen_edges",
                "branches",
            ),
        )
    return result


def _alternative(row):
    development = row.get("development", {})
    dev = _fields(
        development,
        ("status", "reason", "basis", "comparative_value", "selection", "selected_indices"),
    )
    dev.setdefault("status", "unknown")
    dev["targets"] = [_target(target) for target in development.get("targets", [])]
    return {
        "choice": _fields(row["choice"], ("uci", "san", "child")),
        "admission": row["admission"],
        "fit": row.get("fit", {"status": "unknown"}),
        "development": dev,
        "preparation": _preparation(row.get("preparation", {})),
    }


def rationale(course):
    old = course["rationale"]
    judgments = old["judgments"]
    return {
        "version": "opening-recommendation-handoff-v1",
        "branch": old["branch"],
        "sample": old["sample"],
        "partial": old["partial"],
        "selected": old["selected"],
        "input_state_sha256": old["input_state_sha256"],
        "judgments": {
            **_fields(
                judgments,
                (
                    "status",
                    "nominal_control",
                    "reference_role",
                    "fit",
                    "development",
                    "owned_style",
                    "public_style",
                ),
            ),
            "owned_projection": _fields(
                judgments.get("owned_projection", {}),
                (
                    "status",
                    "version",
                    "prepared_at",
                    "scope",
                    "limits",
                    "content_sha256",
                    "coverage",
                ),
            ),
            "alternatives": [_alternative(row) for row in judgments["alternatives"]],
            "reference_targets": [_target(target) for target in judgments["reference_targets"]],
        },
    }
