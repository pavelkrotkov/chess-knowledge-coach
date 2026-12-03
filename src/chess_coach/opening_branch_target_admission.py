"""Admit one checked evidence row to the shared target accumulator."""

from .opening_branch_target_evidence import item as checked_item
from .opening_branch_target_fact import describe


def accept(self, pair, row):
    self.budget.check()
    item, fact, reason = checked_item(
        self.db,
        self.learner,
        row,
        self.selected,
        self.cache,
        self.parts,
        self.excluded,
        self.budget,
    )
    if reason:
        self.unknown[reason] += 1
        self.incomplete = True
    if pair == ("fork", "execute"):
        self.fork.accept(self.selected, row, item)
    if item is None:
        return
    if self.nominal == "unknown" or item["nominal_control"] != self.nominal:
        self.excluded["nominal context mismatch"] += 1
        return
    key = (item["game_key"], item["position_id"], *pair)
    if key in self.seen:
        self.excluded["duplicate decision"] += 1
        return
    self.seen.add(key)
    detail, subtype = describe(row, item, fact)
    self.groups.setdefault((*pair, detail, subtype), []).append(item)
