"""Retain strict legacy fork observations from the shared bounded scan."""


class LegacyFork:
    def __init__(self):
        self.items, self.seen = [], set()
        self.checked, self.unavailable = False, False

    def start(self, pair, truncated):
        if pair == ("fork", "execute"):
            self.checked = True
            self.unavailable |= truncated

    def accept(self, selected, row, item):
        occurrence = selected.get(row["game_id"])
        if occurrence is None or type(row["ply"]) is not int or row["ply"] <= occurrence["ply"]:
            return
        if item is None or item["currentness"] != "marker matches; proof not replayed":
            self.unavailable = True
            return
        key = item["game_key"], item["position_id"]
        if key in self.seen:
            self.unavailable = True
            return
        self.seen.add(key)
        fields = (
            "id",
            "position_id",
            "game_id",
            "ply",
            "skill",
            "operation",
            "game_key",
            "family",
            "version",
            "outcome",
            "review",
            "currentness",
            "decision",
            "nominal_control",
        )
        self.items.append({name: item[name] for name in fields})

    def result(self):
        return self.items if self.checked and not self.unavailable else None
