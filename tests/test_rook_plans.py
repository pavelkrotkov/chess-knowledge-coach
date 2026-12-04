"""Synthetic rook choices preserve legal boundaries and descriptive provenance."""

import sys
from datetime import UTC, datetime

import chess
import chess.engine
import chess.pgn

from chess_coach.db import Database
from chess_coach.evidence_review import inspect_evidence, review_evidence
from chess_coach.ingest import ingest_pgn
from chess_coach.lesson_narrative import build
from chess_coach.mastery_eligibility import eligible_contexts
from chess_coach.pipeline_config import PipelineConfig
from chess_coach.pipeline_inputs import engine_identity, game_input
from chess_coach.pipeline_work import run_analysis
from chess_coach.recurrence_report import report
from chess_coach.rook_plan_probe import state
from chess_coach.rook_plan_worker import process_rook_plans
from chess_coach.web import create_app

FEN = "r6k/8/8/8/8/8/8/R6K w - - 0 1"


def line(pv):
    return {"status": "limited", "score_kind": "cp", "score_bound": "exact", "pv": pv}


class Engine:
    def __init__(self):
        self.id = {"name": "Synthetic"}
        self.options = {}

    def configure(self, settings):
        pass

    def analyse(self, board, limit, multipv, root_moves=None):
        if not board.move_stack:
            root = root_moves[0] if root_moves else chess.Move.from_uci("a1a5")
            reply = chess.Move.from_uci("a8a5" if root.uci() == "a1a5" else "h8g7")
            moves = [root, reply]
        else:
            moves = [root_moves[0] if root_moves else next(iter(board.legal_moves))]
        return [
            {
                "score": chess.engine.PovScore(chess.engine.Cp(0), board.turn),
                "pv": moves,
                "nodes": 100,
                "depth": 5,
            }
        ]

    def quit(self):
        pass


def test_worker_review_recurrence_browser_and_currentness(tmp_path, monkeypatch):
    db = Database(tmp_path / "fixture.sqlite")
    db.initialize()
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda _: Engine())
    config = PipelineConfig(learner="fixture_learner", engine_path=sys.executable, nodes=100)
    for day in (1, 2, 3):
        board = chess.Board(FEN)
        game = chess.pgn.Game()
        game.setup(board)
        game.headers.update(
            {
                "White": "fixture_learner",
                "Black": "fixture_opponent",
                "UTCDate": f"2026.01.{day:02}",
                "UTCTime": "12:00:00",
                "Result": "*",
            }
        )
        game.add_variation(board.parse_uci("h1g1"))
        ingest_pgn(db, str(game))
        game_id = db.connection.execute("SELECT MAX(id) FROM games").fetchone()[0]
        assert (
            run_analysis(
                db, game_id, game_input(db, game_id), config, engine_identity(sys.executable)
            )["status"]
            == "complete"
        )
    worker = process_rook_plans(db, config)
    assert worker["processed"] == 3 and worker["outcomes"] == {"descriptive": 3}
    assert process_rook_plans(db, config)["replayed"] == 3
    evidence_id = db.connection.execute(
        "SELECT MAX(id) FROM evidence_mappings WHERE skill='open_files'"
    ).fetchone()[0]
    evidence = inspect_evidence(db, evidence_id)
    assert evidence["rook_plan_currentness"] == "current" and evidence["outcome"] == "ambiguous"
    review_evidence(db, evidence_id, decision="accept", actor="fixture")
    eligible, reasons = eligible_contexts(
        db, "fixture_learner", "open_files", "evaluate", datetime.now(UTC)
    )
    assert not eligible and reasons["pawn_family_unvalidated"] == 1
    args = (
        db,
        "fixture_learner",
        "2026-01-01T00:00:00+00:00",
        "2026-02-01T00:00:00+00:00",
        "2025-12-01T00:00:00+00:00",
    )
    group = report(*args, skill="open_files", operation="evaluate")["current"][0]
    assert group["independent_games"] == group["ambiguous"] == 3
    assert group["successes"] == group["misses"] == 0
    with monkeypatch.context() as patch:

        def no_inference(*args):
            raise AssertionError("published lessons must not rerun the detector")

        patch.setattr("chess_coach.rook_plan_source.lesson", no_inference)
        coaching = build(db, "fixture_learner", group)
    assert "ambiguous descriptive observations, not skill evidence" in coaching["qualification"]
    assert len(coaching["examples"]) == 3
    assert any("bounded exchange gains 5" in fact for fact in coaching["examples"][0]["facts"])
    app = create_app(
        db_path=tmp_path / "fixture.sqlite",
        subject="fixture_learner",
        actor="fixture",
        corpus="fixture",
        login="fixture",
        origin="https://coach.invalid",
    )
    client = app.test_client()
    headers = {"Tailscale-User-Login": "fixture"}
    page = client.get("/decisions/1", base_url="https://coach.invalid", headers=headers)
    assert (
        page.status_code == 200
        and b"Counterplan" in page.data
        and b"bounded exchange gains 5" in page.data
        and b"After Ra5" in page.data
        and b"Rxa5" in page.data
        and b"Next inspection" in page.data
        and b"/games/1/capture-opportunities" in page.data
    )
    db.connection.execute(
        "UPDATE decision_analysis_lines SET score_value=score_value+1 WHERE position_id=3 AND role='best'"
    )
    db.connection.commit()
    assert state(db, 3, "fixture_learner") == "needed"
    assert inspect_evidence(db, evidence_id)["rook_plan_currentness"] == "stale"
    changed = process_rook_plans(db, config)
    assert changed["processed"] == 1
    assert inspect_evidence(db, evidence_id)["review_status"] == "accepted"
    assert inspect_evidence(db, evidence_id)["lifecycle_status"] == "superseded"
    _public_rook_index_workflow(tmp_path, monkeypatch)


def _public_rook_index_workflow(tmp_path, monkeypatch):
    """Qualify White and Black rook witnesses from isolated indexed histories."""
    import base64
    import contextlib
    import hashlib
    import io
    import json
    import random
    import subprocess
    import time
    from copy import deepcopy

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_rook_compare as rook_compare
    import chess_coach.opening_public_rook_scan as rook_scan
    import chess_coach.ops_opening_profile as profile_cli
    from chess_coach.material_exchange import exchange
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_profile_cli_report import report as profile_report
    from chess_coach.opening_public_rook_compare import compare, verify
    from chess_coach.opening_public_rook_consequence import measure_pair
    from chess_coach.opening_public_rook_exchange import Limit, clock
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot

    histories = (
        ("a4 e6 Ra3 g5 c4 b5 cxb5 Nf6 Rc3 a6 Rc5 d6 Rxg5", "white", "e2e4"),
        ("e4 e6 b3 a5 e5 Ra6 g4 c5 b4 cxb4 Nf3 Rc6 a3 Rc4 d3 Rxg4", "black", "e7e5"),
    )

    def game(moves, white, black):
        board = chess.Board()
        for san in moves.split():
            board.push_san(san)
        result = chess.pgn.Game.from_board(board)
        result.headers.update(
            Event="Rated Blitz game",
            White=white,
            Black=black,
            Result="1-0",
            Date="2026.10.01",
            UTCDate="2026.10.01",
            UTCTime="12:06:00",
            TimeControl="600+0",
            WhiteElo="1700",
            BlackElo="1650",
        )
        return board, result

    root = tmp_path / "public-rook-file"
    planning, data = root / ".runtime" / "planning", root / ".runtime" / "data"
    planning.mkdir(parents=True, mode=0o700)
    data.mkdir(mode=0o700)
    db_path = data / "synthetic.sqlite"
    with monkeypatch.context() as patch:
        patch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        db = Database(db_path)
        db.initialize()
        import_snapshot(db)
        decisions = []
        public = []
        for index, (moves, color, alternative) in enumerate(histories):
            board, owned = game(
                moves,
                "learner" if color == "white" else "synthetic peer",
                "learner" if color == "black" else "synthetic peer",
            )
            ingest_pgn(db, str(owned))
            game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
            ply = 1 if color == "white" else 2
            position_id = db.connection.execute(
                "SELECT id FROM positions WHERE game_id=? AND ply=?", (game_id, ply)
            ).fetchone()[0]
            classify_game(db, game_id, version=VERSION, source_url=SOURCE)
            decisions.append((game_id, position_id, alternative, board))
            _, sample = game(moves, f"Reference {index}", f"Peer {index}")
            public.append(str(sample))
        for index, moves in enumerate(("e4 e5", "d4 d5")):
            _, sample = game(moves, f"Other {index}", f"Opponent {index}")
            public.append(str(sample))
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        noise = base64.b64encode(random.Random(800).randbytes(1_400_000)).decode()
        compressed = subprocess.run(
            ["/usr/bin/zstd", "-q", "-c"],
            input=("\n\n".join(public) + "\n\n{" + noise).encode(),
            stdout=subprocess.PIPE,
            check=True,
        ).stdout
        assert len(compressed) > PREFIX_BYTES
        prefix = compressed[:PREFIX_BYTES]

        def response(request):
            return httpx.Response(
                206,
                headers={
                    "Content-Range": f"bytes 0-{PREFIX_BYTES - 1}/{PREFIX_BYTES * 2}",
                    "Content-Length": str(PREFIX_BYTES),
                    "ETag": '"synthetic-rook-file"',
                },
                content=prefix,
                request=request,
            )

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            acquire(root, "learner", client=client)
        assert build_recent(root, "learner")["accepted"] == 4
        assert build_history(root, "learner")["accepted"] == 4
        patch.setenv("CHESS_DB", str(db_path))
        patch.setenv("CHESS_SUBJECT", "learner")
        cases = (
            ("c3c5", "f8c5", "d7d6", "c5g5"),
            ("c6c4", "f1c4", "d2d3", "c4g4"),
        )
        for (game_id, position_id, alternative, board), expected in zip(
            decisions, cases, strict=True
        ):
            args = [
                "opening-profile",
                "--project-root",
                str(root),
                "--game-id",
                str(game_id),
                "--position-id",
                str(position_id),
                "--alternative",
                alternative,
                "--reference",
                "recent",
                "--proof-kind",
                "rook_file",
            ]
            try:
                direct = profile_report(
                    root,
                    "learner",
                    game_id,
                    position_id,
                    alternative,
                    "recent",
                    proof_kind="rook_file",
                )
            except Exception as error:
                color = "white" if expected[0] == "c3c5" else "black"
                error.add_note(f"synthetic rook profile fixture: {color}")
                raise
            assert direct["public_preparation"] is None
            patch.setattr(sys, "argv", args)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            initial = json.loads(output.getvalue())
            assert initial["public_preparation"] is None
            assert (initial["decision_ply"], initial["color"]) == (
                direct["decision_ply"],
                direct["color"],
            )

            patch.setattr(sys, "argv", [*args, "--prepare-public"])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            prepared = json.loads(output.getvalue())
            assert prepared["version"] == "public-opening-rook-file-v1"
            assert prepared["rook_file_policy"]["exchange_nodes_per_game"] == 64
            assert prepared["branches"]["played"]["selected"] >= 1
            assert prepared["branches"]["alternative"]["selected"] >= 1
            assert prepared["branches"]["alternative"]["example"] is None
            witness = prepared["branches"]["played"]["example"]
            assert witness is not None
            proof = witness["proof"]
            assert proof["entry"]["uci"] == expected[0]
            assert proof["entry"]["file"] == "half-open"
            from chess_coach.opening_integrated_example import example as compact_example

            compact = compact_example(witness)
            assert compact["proof"]["entry"]["rook_square"] == proof["entry"]["rook_square"]
            assert compact["proof"]["entry"]["file"] == "half-open"
            assert compact["proof"]["entry"]["enemy_half"] == proof["entry"]["enemy_half"]
            assert compact["proof"]["entry"]["activity"]["status"] == "supported"
            assert compact["proof"]["entry"]["captures"] == proof["entry"]["captures"]
            assert proof["alternative"]["uci"] == ("c3a3" if expected[0] == "c3c5" else "c6a6")
            assert any(
                move["uci"] == expected[1] and move["gain"] > 0
                for move in proof["entry"]["captures"]
            )
            activity = proof["entry"]["activity"]
            assert activity["status"] == "supported"
            assert (activity["reply_uci"], activity["capture_uci"], activity["gain"]) == (
                expected[2],
                expected[3],
                1,
            )
            moves = [move.uci() for move in board.move_stack]
            original_fen = board.fen(en_passant="fen")
            original_moves = moves.copy()
            source_root = chess.Board()
            for uci in moves[: witness["ply"] - 1]:
                source_root.push_uci(uci)
            other = source_root.parse_uci(proof["alternative"]["uci"])
            assert other in source_root.legal_moves and other.uci() != proof["entry"]["uci"]
            assert source_root.piece_at(chess.parse_square(proof["rook"])) == chess.Piece(
                chess.ROOK, source_root.turn
            )
            beneficiary = "white" if source_root.turn else "black"
            opponent = "black" if source_root.turn else "white"
            assert witness["side_to_move"] == activity["beneficiary"] == beneficiary
            assert all(capture["beneficiary"] == opponent for capture in proof["entry"]["captures"])
            assert proof["version"] == "public-opening-rook-file-v1"
            assert proof["ply"] == witness["ply"]
            with pytest.raises(Limit):
                verify(moves, witness["ply"], proof["frontier"], proof, [0], 0)
            assert verify(
                moves, witness["ply"], proof["frontier"], proof, [0], time.monotonic() + 10
            )
            if expected[0] == "c3c5":
                # The source-root alternative creates EP; the named legal reply
                # clears it, but that must not make the earlier state supported.
                entry = source_root.parse_uci(proof["entry"]["uci"])
                ep_alternative = source_root.parse_uci("b2b4")
                ep_board = source_root.copy(stack=True)
                ep_board.push(ep_alternative)
                assert ep_board.ep_square == chess.B3
                reply = ep_board.parse_uci("d8e7")
                after_reply = ep_board.copy(stack=True)
                after_reply.push(reply)
                assert after_reply.ep_square is None
                capture = after_reply.parse_uci("c3c7")
                oracle_budget = [0]
                assert (
                    exchange(
                        after_reply,
                        capture,
                        budget=oracle_budget,
                        check=clock(time.monotonic() + 10, oracle_budget),
                    )
                    == 1
                )
                shared_budget = [0]
                measured = measure_pair(
                    source_root,
                    entry,
                    ep_alternative,
                    reply,
                    shared_budget,
                    clock(time.monotonic() + 10, shared_budget),
                )
                assert measured["entry"]["activity"]["status"] == "supported"
                assert measured["alternative"]["captures"] is None
                assert measured["alternative"]["activity"]["status"] == "unavailable"
            bounded = compare(moves, witness["ply"], witness["ply"], [0], time.monotonic() + 10)
            assert bounded is not None
            assert bounded["entry"]["activity"]["status"] == "unavailable"
            assert not verify(["e2e4"], 1, 1, None, [0], time.monotonic() + 10)
            changed_history = moves.copy()
            first, second = (1, 3) if moves[0] == "a2a4" else (0, 2)
            changed_history[first], changed_history[second] = (
                changed_history[second],
                changed_history[first],
            )
            transposed = chess.Board()
            for uci in changed_history[: witness["ply"] - 1]:
                transposed.push_uci(uci)
            assert transposed.fen(en_passant="fen") == source_root.fen(en_passant="fen")
            assert not verify(
                changed_history,
                witness["ply"],
                proof["frontier"],
                proof,
                [0],
                time.monotonic() + 10,
            )
            assert board.fen(en_passant="fen") == original_fen and moves == original_moves
            altered = deepcopy(proof)
            altered["entry"]["captures"][0]["gain"] += 1
            assert not verify(
                moves, witness["ply"], proof["frontier"], altered, [0], time.monotonic() + 10
            )

            def forbidden(*_args, **_kwargs):
                raise AssertionError("proof, engine, provider, or learning on private read")

            with patch.context() as read:
                read.setattr(rook_scan, "compare", forbidden)
                read.setattr(rook_compare, "verify", forbidden)
                read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
                read.setattr(httpx.Client, "send", forbidden)
                read.setattr(mastery, "update_mastery", forbidden)
                read.setattr(objective_worker, "process", forbidden)
                read.setattr(sys, "argv", args)
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    profile_cli.main()
                shown = json.loads(output.getvalue())["public_preparation"]
                assert shown["rook_file_status"] == "prepared"
                assert shown["branches"]["played"]["example"] == witness
                app = create_app(
                    db_path=db_path,
                    project_root=root,
                    subject="learner",
                    actor="fixture",
                    corpus="test",
                    login="fixture",
                    origin="https://coach.invalid",
                )
                client = app.test_client()
                route = f"/repertoire/games/{game_id}/openings/{position_id}/profile"
                assert client.get(route, base_url="https://coach.invalid").status_code == 403
                query = {
                    "reference": "recent",
                    "alternative": alternative,
                    "proof_kind": "rook_file",
                }
                page = client.get(
                    route,
                    query_string=query,
                    base_url="https://coach.invalid",
                    headers={"Tailscale-User-Login": "fixture"},
                )
                assert page.status_code == 200
                assert b"no-store" in page.headers["Cache-Control"].encode()
                assert b"Prepared public rook-file comparisons" in page.data
                assert b"Public example" in page.data
                assert b"not a forced reply" in page.data
                prefix_path = planning / PREFIX_NAME
                original = prefix_path.read_bytes()
                prefix_path.chmod(0o600)
                try:
                    with prefix_path.open("r+b") as stream:
                        stream.write(bytes([original[0] ^ 1]))
                    stale = client.get(
                        route,
                        query_string=query,
                        base_url="https://coach.invalid",
                        headers={"Tailscale-User-Login": "fixture"},
                    )
                    assert stale.status_code == 200
                    assert b"No current rook-file preparation" in stale.data
                finally:
                    with prefix_path.open("r+b") as stream:
                        stream.write(original[:1])
                    prefix_path.chmod(0o400)
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before
