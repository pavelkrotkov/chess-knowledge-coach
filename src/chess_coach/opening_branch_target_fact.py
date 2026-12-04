"""Dispatch checked owned facts to their finite domain contracts."""

from .opening_branch_target_discovery_fact import subtype as discovery_subtype
from .opening_branch_target_fork_fact import subtype as fork_subtype
from .opening_branch_target_mate_fact import subtype as mate_subtype
from .opening_branch_target_material import subtype as material_subtype
from .opening_branch_target_pin_fact import _origin as pin_origin


def describe(row, item, fact):
    pair = row["skill"], row["operation"]
    if pair in {("absolute_pin", "prevent"), ("relative_pin", "prevent")}:
        return pin_origin(row, item, fact), None
    if row["skill"] == "hanging_piece":
        return None, material_subtype(row, fact, item)
    if row["skill"] == "fork":
        return None, fork_subtype(row, fact, item)
    if row["skill"] == "discovered_attack":
        return None, discovery_subtype(row, fact)
    if row["skill"] in {"mate_in_one", "back_rank"}:
        return None, mate_subtype(row, fact, item)
    return None, None
