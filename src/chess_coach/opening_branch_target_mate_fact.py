"""Classify owned immediate-mate and back-rank observation facts."""


def subtype(row, fact, _item):
    payload = fact.get("payload")
    if not isinstance(payload, dict):
        return None
    pair = row["skill"], row["operation"]
    if pair == ("back_rank", "prevent"):
        defense = payload.get("defense")
        if isinstance(defense, dict) and defense.get("status") == "opportunity":
            return {
                "newly_allowed": "created_backrank",
                "anchored_preexisting": "anchored_backrank",
            }.get(defense.get("origin"))
    if pair == ("mate_in_one", "execute") and payload.get("immediate_mates"):
        return "immediate_mate"
    return None
