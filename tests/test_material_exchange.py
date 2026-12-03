"""Synthetic material exchanges honor legal and bounded semantics."""

import chess

from chess_coach.material_exchange import exchange


def line(moves):
    return {
        "status": "limited",
        "score_kind": "cp",
        "score_value": 0,
        "score_bound": "exact",
        "pv": " ".join(moves),
        "root_move": moves[0],
    }


def test_recorded_capture_and_missed_capture_are_bounded_observations(monkeypatch):
    from chess_coach.material_observation import material_observation

    board = chess.Board("4k3/8/8/8/3q4/8/8/3RK3 w - - 0 1")
    assert board.is_valid()
    assert exchange(board, chess.Move.from_uci("d1d4")) == 9
    best = {**line(["d1d4", "e8f8"]), "score_value": 500}
    played = line(["e1f1", "e8f8"])
    missed = material_observation(board, "e1f1", best, played)
    assert missed["outcome"] == "failure" and missed["target"] == "d4"
    assert missed["best"]["san"] == ["Rxd4", "Kf8"]
    assert missed["exchange_gain"] == 9 and "only" in missed["boundary"]
    taken = material_observation(board, "d1d4", best, best)
    assert taken["outcome"] == "success"

    # A legal opponent reply elsewhere can refute retained gain, even when an
    # earlier reply is unsupported. This is not a verdict on the played move.
    from chess_coach.capture_game_replies import inspect as inspect_replies
    from chess_coach.capture_game_roots import inspect as inspect_root

    counterexample = chess.Board("r3k3/8/8/8/3q4/8/7K/Q2R4 w - - 0 1")
    capture = chess.Move.from_uci("d1d4")
    after = counterexample.copy()
    after.push(capture)
    replies = list(after.legal_moves)
    refutation = chess.Move.from_uci("a8a1")
    assert refutation in replies and not after.gives_check(refutation)
    assert any(after.gives_check(reply) for reply in replies[: replies.index(refutation)])
    assert inspect_replies(counterexample, capture) == "disproved"
    assert inspect_root(counterexample, capture) == "outside"
    from chess_coach.capture_game_proof import classify

    only_capture = chess.Board("4k3/8/5n2/3Q4/7q/8/K7/7R w - - 0 1")
    assert classify(only_capture, "h1h4", 1, lambda: 0) == ("no_opportunity", None)
    ticks = iter([0, 0, 0, 2])
    assert classify(only_capture, "h1h4", 1, lambda: next(ticks, 2)) == ("unknown", "deadline")
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.capture_game_replies.MAX_REPLIES", 0)
        assert inspect_replies(counterexample, capture) == "unknown"
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.capture_game_replies.reply_status", lambda *_: "unknown")
        assert inspect_replies(counterexample, capture) == "unknown"
    assert counterexample.fen() == "r3k3/8/8/8/3q4/8/7K/Q2R4 w - - 0 1"
    # The game audit proves the same opportunity before inspecting either choice.
    from chess_coach.capture_game_proof import opportunities

    roots, unresolved, reason = opportunities(board, 1, lambda: 0)
    assert roots == {"d1d4"} and not unresolved and reason is None
    assert classify(board, "d1d4", 1, lambda: 0) == ("played", None)
    assert classify(board, "e1f1", 1, lambda: 0) == ("other", None)
    assert classify(chess.Board(), "e2e4", 1, lambda: 0) == ("no_opportunity", None)
    defended = chess.Board("4k3/8/8/2p5/3q4/8/8/3RK3 w - - 0 1")
    assert defended.is_valid()
    assert exchange(defended, chess.Move.from_uci("d1d4")) == 4
    assert classify(defended, "e1f1", 1, lambda: 0) == ("no_opportunity", None)
    checking = chess.Board("3k4/8/8/8/3q4/8/8/3RK3 w - - 0 1")
    from chess_coach.material_check_proof import checking_capture

    proof = checking_capture(checking, capture)
    assert proof == {"minimum_gain": 9, "legal_replies": 4}
    roots, unresolved, reason = opportunities(checking, 1, lambda: 0)
    assert roots == {"d1d4"} and not unresolved and reason is None
    assert classify(checking, "d1d4", 1, lambda: 0) == ("played", None)
    assert classify(checking, "e1f1", 1, lambda: 0) == ("other", None)
    assert classify(checking.mirror(), "d8d5", 1, lambda: 0) == ("played", None)
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.material_check_proof.MAX_CHECK_REPLIES", 0)
        assert inspect_root(checking, capture) == "unknown"
    recaptured_check = chess.Board("3k4/8/8/2p5/3q4/8/8/3RK3 w - - 0 1")
    assert inspect_root(recaptured_check, capture) == "outside"
    assert classify(recaptured_check, "e1f1", 1, lambda: 0) == ("no_opportunity", None)
    uncertain_check = chess.Board("3k4/4N3/8/8/3q4/8/8/3RK3 w - - 0 1")
    assert inspect_root(uncertain_check, capture) == "unknown"
    assert classify(uncertain_check, "e1f1", 1, lambda: 0) == ("unknown", "unresolved_capture")
    unknown_history = chess.Board("4k3/8/8/8/3q4/8/8/3RK3 w - - 8 1")
    assert classify(unknown_history, "e1f1", 1, lambda: 0) == ("unknown", "unsupported_history")
    ticks = iter([0, 2])
    assert classify(chess.Board(), "e2e4", 1, lambda: next(ticks, 2)) == ("unknown", "deadline")
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.capture_game_proof.MAX_CANDIDATES", 0)
        assert classify(board, "e1f1", 1, lambda: 0) == ("unknown", "candidate_limit")
    with monkeypatch.context() as patch:
        patch.setattr(
            "chess_coach.capture_game_proof.opportunities",
            lambda *_: ({"d1d4"}, {"e1f1"}, None),
        )
        assert classify(board, "d1d4", 1, lambda: 0) == ("played", None)
        assert classify(board, "d1a1", 1, lambda: 0) == ("other", None)
        assert classify(board, "e1f1", 1, lambda: 0) == (
            "opportunity_unresolved",
            "played_capture_unresolved",
        )
    from chess_coach.capture_game_counts import add, empty, finish

    counts = empty(42)
    for number in range(20):
        add(
            counts,
            {"position_id": number, "played_move": "e1f1"},
            "unknown",
            "unresolved_capture",
            board,
        )
        add(
            counts,
            {"position_id": number, "played_move": "e1f1"},
            "opportunity_unresolved",
            "unresolved",
            board,
        )
    add(counts, {"position_id": 99, "played_move": "d1d4"}, "played", None, board)
    add(counts, {"position_id": 100, "played_move": "e1f1"}, "other", None, board)
    result = finish(counts)
    assert len(result["examples"]) == 20
    assert [row["position_id"] for row in result["examples"][:2]] == [99, 100]
    assert result["examples"][0]["played_san"] == "Rxd4"
    assert not result["complete"]
    monkeypatch.setattr("chess_coach.capture_game_roots.inspect_replies", lambda *_: "unknown")
    assert classify(board, "e1f1", 1, lambda: 0) == ("unknown", "unresolved_capture")
    assert board.fen() == "4k3/8/8/8/3q4/8/8/3RK3 w - - 0 1"


def test_material_protection_and_exposed_loss_are_observed():
    from chess_coach.material_observation import material_observation

    board = chess.Board("4k3/8/8/2b5/3R4/8/P7/7K w - - 0 1")
    assert board.is_valid()
    best = {**line(["d4d5", "e8f8"]), "score_value": 500}
    protected = material_observation(board, "d4d5", best, best)
    assert protected["kind"] == "material_protection" and protected["outcome"] == "success"
    assert protected["target"] == "d5" and "hypothetical" in protected["boundary"]
    played = line(["a2a3", "c5d4"])
    missed = material_observation(board, "a2a3", best, played)
    assert missed["kind"] == "material_protection" and missed["outcome"] == "failure"
    assert missed["played"]["san"][1] == "Bxd4"


def test_pawn_exchange_evidence_is_checked_and_history_is_preserved(monkeypatch):
    from dataclasses import FrozenInstanceError, replace

    import pytest

    import chess_coach.pawn_exchange_contract as contract
    from chess_coach.pawn_exchange_contract import assess, verify
    from chess_coach.pawn_exchange_types import Request

    board = chess.Board()
    history = (
        "d4",
        "d5",
        "c4",
        "dxc4",
        "e4",
        "f5",
        "exf5",
        "Nf6",
        "Nf3",
        "Nh5",
        "Ne5",
        "Nf4",
        "h3",
        "Ng6",
    )
    for san in history:
        move = board.parse_san(san)
        assert move in board.legal_moves
        board.push(move)
    original = (
        board.fen(en_passant="fen", promoted=True),
        board.root().fen(en_passant="fen", promoted=True),
        tuple(board.move_stack),
        board.chess960,
    )
    request = Request(board, "d4", "e5", "a2a3", "d4d5", "g6e5")
    budget = [0]
    result = assess(request, deadline=10.0, budget=budget, clock=lambda: 0.0)
    assert result.status == "supported" and result.reason is None
    evidence = result.evidence
    assert evidence is not None
    assert evidence.pawn_kind == "isolated"
    assert (evidence.capture, evidence.pawn_recapture) == ("g6e5", "d4e5")
    assert (evidence.opponent_supported_gain, evidence.opponent_unsupported_gain) == (0, 3)
    assert evidence.owner_difference == 3

    # The same original-history piece has a separate locally favorable capture.
    import time

    from chess_coach.opening_public_pawn_consequence import Limit
    from chess_coach.opening_public_pawn_search import inspect

    state = {
        "pairs": 0,
        "activity": 0,
        "budget": [0],
        "incomplete": False,
        "unsupported": False,
        "applicable": False,
    }
    active = inspect(board, chess.Move.from_uci("a2a3"), state, time.monotonic() + 5)
    assert active is not None
    assert active["move"] == "e5c4" and active["gain"] == 1
    assert active["defense"]["pawn_origin"] == "d4"
    assert active["defense"]["target"] == "e5"
    assert active["defense"]["capture"] == "g6e5"
    assert 0 < active["nodes_used"] < 64
    assert (
        board.fen(en_passant="fen", promoted=True),
        board.root().fen(en_passant="fen", promoted=True),
        tuple(board.move_stack),
        board.chess960,
    ) == original
    with pytest.raises(Limit):
        inspect(board, chess.Move.from_uci("a2a3"), state, time.monotonic() - 1)

    assert (evidence.nodes_used, evidence.node_limit, evidence.ply_limit, budget[0]) == (
        3,
        64,
        6,
        3,
    )
    fresh_budget = [7]
    assert verify(request, result, deadline=20.0, budget=fresh_budget, clock=lambda: 0.0)
    assert fresh_budget == [10]
    changed = replace(result, evidence=replace(evidence, capture="g6f4"))
    assert not verify(request, changed, deadline=10.0, budget=[0], clock=lambda: 0.0)
    changed_request = replace(request, capture_uci="g6f4")
    assert assess(changed_request, deadline=10.0, budget=[0], clock=lambda: 0.0).status == "unknown"
    assert not verify(changed_request, result, deadline=10.0, budget=[0], clock=lambda: 0.0)
    wrong_pawn = replace(request, pawn_square="d5")
    assert assess(wrong_pawn, deadline=10.0, budget=[0], clock=lambda: 0.0).status == "unknown"
    assert not verify(wrong_pawn, result, deadline=10.0, budget=[0], clock=lambda: 0.0)

    missing_stack = replace(request, board=board.copy(stack=False))
    missing = assess(missing_stack, deadline=10.0, budget=[0], clock=lambda: 0.0)
    assert (missing.status, missing.reason, missing.evidence) == ("unknown", "history", None)
    altered_clock = board.copy(stack=True)
    altered_clock.halfmove_clock += 1
    altered_before = (
        altered_clock.fen(en_passant="fen", promoted=True),
        altered_clock.halfmove_clock,
        tuple(altered_clock.move_stack),
    )
    altered_request = replace(request, board=altered_clock)
    mismatched = assess(altered_request, deadline=10.0, budget=[0], clock=lambda: 0.0)
    assert (mismatched.status, mismatched.reason, mismatched.evidence) == (
        "unknown",
        "history",
        None,
    )
    assert not verify(altered_request, result, deadline=10.0, budget=[0], clock=lambda: 0.0)
    assert altered_before == (
        altered_clock.fen(en_passant="fen", promoted=True),
        altered_clock.halfmove_clock,
        tuple(altered_clock.move_stack),
    )

    guarded = board.copy(stack=True)
    for san in ("a4", "a6", "a5", "b5"):
        move = guarded.parse_san(san)
        assert move in guarded.legal_moves
        guarded.push(move)
    assert guarded.is_valid()
    assert guarded.ep_square == chess.B6
    assert chess.Move.from_uci("a5b6") in guarded.legal_moves
    target = chess.E5
    capture = chess.Move.from_uci("g6e5")
    for root_uci, expected_replies in (("h3h4", ["d4e5"]), ("d4d5", [])):
        branch = guarded.copy(stack=True)
        root_move = chess.Move.from_uci(root_uci)
        assert root_move in branch.legal_moves and not branch.is_capture(root_move)
        assert not branch.gives_check(root_move) and root_move.promotion is None
        branch.push(root_move)
        assert branch.ep_square is None
        attacks = [
            move.uci()
            for move in branch.legal_moves
            if move.to_square == target and branch.is_capture(move)
        ]
        assert attacks == ["g6e5"] and capture in branch.legal_moves
        branch.push(capture)
        replies = [
            move.uci()
            for move in branch.legal_moves
            if move.to_square == target and branch.is_capture(move)
        ]
        assert replies == expected_replies
        if replies:
            branch.push(chess.Move.from_uci(replies[0]))
            assert not [
                move
                for move in branch.legal_moves
                if move.to_square == target and branch.is_capture(move)
            ]
    ep_request = replace(request, board=guarded, supported_root="h3h4", unsupported_root="d4d5")
    ep_result = assess(ep_request, deadline=10.0, budget=[0], clock=lambda: 0.0)
    assert (ep_result.status, ep_result.reason, ep_result.evidence) == ("unknown", "position", None)

    expired = assess(request, deadline=10.0, budget=[0], clock=lambda: 10.0)
    assert (expired.status, expired.reason, expired.evidence) == ("unknown", "deadline", None)
    exhausted_budget = [64]
    exhausted = assess(request, deadline=10.0, budget=exhausted_budget, clock=lambda: 0.0)
    assert (exhausted.status, exhausted.reason, exhausted.evidence) == (
        "unknown",
        "exchange_incomplete",
        None,
    )
    assert exhausted_budget == [65]
    time_now = [0.0]
    real_proof = contract._proof

    def late_proof(*args):
        value = real_proof(*args)
        time_now[0] = 10.0
        return value

    with monkeypatch.context() as patch:
        patch.setattr(contract, "_proof", late_proof)
        late = assess(request, deadline=10.0, budget=[0], clock=lambda: time_now[0])
    assert (late.status, late.reason, late.evidence) == ("unknown", "deadline", None)
    time_now[0] = 0.0
    real_assess = contract.assess

    def late_assess(*args, **kwargs):
        value = real_assess(*args, **kwargs)
        time_now[0] = 10.0
        return value

    with monkeypatch.context() as patch:
        patch.setattr(contract, "assess", late_assess)
        assert not verify(request, result, deadline=10.0, budget=[0], clock=lambda: time_now[0])
    with pytest.raises(FrozenInstanceError):
        evidence.__setattr__("capture", "g6f4")
    assert original == (
        board.fen(en_passant="fen", promoted=True),
        board.root().fen(en_passant="fen", promoted=True),
        tuple(board.move_stack),
        board.chess960,
    )
