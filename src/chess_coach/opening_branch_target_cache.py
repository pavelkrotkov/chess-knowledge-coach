"""Cache one checked evidence row after exact occurrence chronology."""

from .opening_branch_target_evidence import item


def cached(self, row):
    occurrence = self.selected.get(row["game_id"])
    if occurrence is None or type(row["ply"]) is not int or row["ply"] <= occurrence["ply"]:
        return None, None, None
    cache = self.account.validated if self.account is not None else {}
    if row["id"] not in cache:
        result = item(
            self.db,
            self.learner,
            row,
            self.selected,
            self.cache,
            self.parts,
            self.excluded,
            self.budget,
        )
        if result[0] is not None or result[2] is not None:
            cache[row["id"]] = result
        return result
    return cache[row["id"]]
