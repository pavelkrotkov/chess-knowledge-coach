"""Keep descriptive public branch coverage without copying individual histories."""

FIELDS = (
    "reference",
    "source",
    "license",
    "license_url",
    "source_sha256",
    "index_sha256",
    "index_transform",
    "branch_move",
    "decision_ply",
    "control",
    "matched_candidates",
    "excluded_context",
    "unknown_context",
    "more_matches",
    "coverage",
    "games",
    "families",
    "no_supported_match",
    "window_cutoffs",
    "short_windows",
    "min_span",
    "max_span",
    "center",
    "extended",
    "queens",
    "check_responses",
    "later_history",
)
EXCLUDED = {"example", "examples", "fen", "pgn", "proof", "certificate", "matrix", "records"}


def _mapping(value):
    result = {}
    for name, item in value.items():
        if name not in EXCLUDED:
            result[name] = _value(item)
    if "example" in value or "examples" in value:
        result["example_available"] = bool(value.get("example") or value.get("examples"))
    return result


def _value(value):
    if isinstance(value, list):
        return [_value(item) for item in value]
    if isinstance(value, dict):
        return _mapping(value)
    return value


def summary(value):
    if value is None:
        return None
    return {name: _value(value[name]) for name in FIELDS if name in value}
