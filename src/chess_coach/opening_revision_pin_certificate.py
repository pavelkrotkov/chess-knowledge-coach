"""Check the stored named-pin witness without rerunning its proof."""

import chess


def certified(board, after, reply, named, bad, good, proof):
    if proof["independent_verifier"] != "pin-prevention-verifier-v1":
        return False
    if (bad["uci"], good["uci"]) != (named["bad"], named["good"]):
        return False
    if (
        bad["reason"] != "named_pin_exposure_proved"
        or good["reason"] != "named_pinner_capture_proved"
    ):
        return False
    return _capture(board, after, reply, named, bad["proof"], good)


def _capture(board, after, reply, named, capture, good):
    matched = (
        capture["pinner"] == named["attacker"],
        capture["rear"] == named["rear"],
        chess.square_name(reply.from_square) == named["attacker"],
        after.is_capture(reply),
        capture["san"] == after.san(reply),
        good["san"] == board.san(board.parse_uci(good["uci"])),
    )
    gain = capture["mate"] is True or (
        type(capture["minimum_gain"]) is int and capture["minimum_gain"] >= 3
    )
    return all(matched) and gain
