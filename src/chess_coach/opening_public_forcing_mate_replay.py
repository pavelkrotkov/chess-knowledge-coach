"""Replay the exact claimed mating reply on the original root."""


def replay(board, row):
    proof = row["mate"]
    if proof.get("reason") != "opponent_immediate_checkmate" or proof.get("status") != "incorrect":
        return None
    witness = proof.get("mate_reply")
    if not isinstance(witness, dict):
        raise ValueError("mate reply unavailable")
    after = board.copy(stack=True)
    after.push(after.parse_uci(row["uci"]))
    reply = after.parse_uci(witness["uci"])
    san = after.san(reply)
    after.push(reply)
    if not after.is_checkmate():
        raise ValueError("mate reply changed")
    return {"uci": reply.uci(), "san": san}
