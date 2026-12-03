"""Share identical complete reply lists only within one exact response."""


def share(row):
    sets = {}
    for name in ("mate", "protection"):
        proof = row[name]
        replies = proof.pop("legal_replies", None)
        if replies is None:
            continue
        if replies != sorted(replies) or len(replies) != len(set(replies)):
            raise ValueError("reply list unavailable")
        key = next((key for key, value in sets.items() if value == replies), None)
        if key is None:
            key = f"r{len(sets)}"
            sets[key] = replies
        proof["reply_ref"] = key
        proof["reply_count"] = len(replies)
    row["reply_sets"] = sets
