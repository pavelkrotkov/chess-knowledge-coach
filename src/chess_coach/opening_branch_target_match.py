"""Match only explicitly implemented owned and public domain contracts."""

from .opening_branch_target_discovery import matches as discovery_matches
from .opening_branch_target_fork import _fork, _prevention
from .opening_branch_target_mate import matches as mate_matches
from .opening_branch_target_material import _capture, _protection
from .opening_branch_target_pin import _pin

COMPARATORS = {
    ("hanging_piece", "execute"): ("capture", _capture),
    ("hanging_piece", "prevent"): ("protection", _protection),
    ("fork", "execute"): ("fork", _fork),
    ("fork", "prevent"): ("prevention", _prevention),
}


def matches(target, kind, value, color, branch):
    pair = target["skill"], target["operation"]
    comparator = COMPARATORS.get(pair)
    if comparator is not None:
        expected, check = comparator
        return kind == expected and check(target, value, branch)
    if pair in {("absolute_pin", "prevent"), ("relative_pin", "prevent")}:
        return kind == "pin_prevention" and _pin(value, target, color, branch)
    if target["skill"] == "discovered_attack":
        example = value.get("branches", {}).get(branch, {}).get("example")
        return isinstance(example, dict) and discovery_matches(target, kind, example)
    return mate_matches(target, kind, value, branch)
