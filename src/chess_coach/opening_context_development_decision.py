"""Choose among qualified scoped developmental opportunities."""

from .opening_context_preparation_choice import burden


def _target(result, move):
    candidate = result["candidates"][move]
    keys = ("skill", "operation", "origin", "subtype", "priority")
    return tuple(
        sorted(
            {
                tuple(candidate["targets"][index].get(key) for key in keys)
                for index in candidate["selected_indices"]
            },
            key=repr,
        )
    )


def _compare(result, group, left, right, preference):
    result["eligible"] = [left, right]
    first, second = _target(result, left), _target(result, right)
    priorities = [0 if value[0][4] is None else value[0][4] for value in (first, second)]
    if priorities[0] != priorities[1]:
        choice = [left, right][priorities.index(min(priorities))]
        return {
            **result,
            "status": "provisional",
            "choice": choice,
            "reason": "higher_qualified_target_priority",
        }
    if first != second:
        return {**result, "status": "withheld", "reason": "target_contexts_not_comparable"}
    result["tied"] = [left, right]
    choice = burden(group["items"], [left, right]) if preference == "less_new_material" else None
    if choice is None:
        return {**result, "status": "tie", "reason": "equal_target_priority"}
    return {
        **result,
        "status": "provisional",
        "choice": choice,
        "reason": "elected_less_new_material_after_target_tie",
    }


def decide(result, group, preference):
    if len(result["proved"]) == 1:
        move = result["proved"][0]
        return {
            **result,
            "status": "provisional",
            "choice": move,
            "eligible": [move],
            "provisional": [move],
            "reason": "individual_target_only",
            "comparative_value": "unknown",
        }
    if len(result["proved"]) != 2:
        return {**result, "status": "withheld", "reason": "candidate_target_unavailable"}
    left, right = result["proved"]
    return _compare(result, group, left, right, preference)
