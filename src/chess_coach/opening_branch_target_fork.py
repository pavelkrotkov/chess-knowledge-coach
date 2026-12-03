"""Bounded material-fork facts and checked public consequences."""


def _fork(_target, value, branch):
    played = value.get("branches", {}).get(branch, {})
    example = played.get("forks", {}).get("example")
    return isinstance(example, dict) and example.get("kind") == "material"


def _prevention(target, value, branch):
    subtype = target.get("subtype")
    if subtype not in {"knight_fork_pre_existing", "knight_fork_created"}:
        return False
    origin = subtype.removeprefix("knight_fork_")
    branch_value = value.get("branches", {}).get(branch, {})
    example = branch_value.get("origins", {}).get(origin, {}).get("example")
    if not isinstance(example, dict):
        return False
    expected = "pre_existing" if origin == "pre_existing" else "created_by_recorded_move"
    response = example.get("response")
    return (
        example.get("origin") == expected
        and isinstance(response, dict)
        and response.get("status") == "correct"
    )
