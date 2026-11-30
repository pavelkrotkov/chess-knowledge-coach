"""Exercise anchored public defenses using isolated indexed synthetic games."""

import base64
import contextlib
import hashlib
import io
import json
import random
import subprocess
import sys

import chess
import chess.engine
import chess.pgn
import httpx
import pytest

from chess_coach.db import Database
from chess_coach.ingest import ingest_pgn
from chess_coach.objective_short_history import history_hash
from chess_coach.opening_classification import classify_game
from chess_coach.opening_full_history_build import build as build_history
from chess_coach.opening_recent_acquire import acquire
from chess_coach.opening_recent_index import build as build_recent
from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot
from chess_coach.web import create_app

TAIL = (
    "d4 Bg4 dxe5 Bxf3 Qxf3 dxe5 Bc4 Nf6 Qb3 Qe7 Nc3 c6 "
    "Bg5 b5 Nxb5 cxb5 Bxb5+ Nbd7 O-O-O Rd8 Rxd7 Rxd7 Rd1 "
    "Qe6 Bxd7+ Nxd7 a3 Nb8 h3 "
)


def _games():
    games = []
    for branch in ("e4 e5 Nf3 d6 ", "e4 d6 Nf3 e5 "):
        # The second complete synthetic record ends by resignation after a legal continuation.
        for ending in ("a6 Rd8#", "Qd7 Rxd7 Kxd7"):
            board = chess.Board()
            for san in (branch + TAIL + ending).split():
                board.push_san(san)
            game = chess.pgn.Game.from_board(board)
            number = len(games)
            game.headers.update(
                Event="Rated Blitz game",
                White=f"Peer {number}-1100",
                Black=f"Reference {number}-1200",
                Result="1-0",
                Date="2026.10.01",
                TimeControl="600+0",
                WhiteElo="1650",
                BlackElo="1700",
            )
            games.append((game, [move.uci() for move in board.move_stack]))
    return games


def workflow(tmp_path, monkeypatch):
    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_created_backrank_example as example
    import chess_coach.opening_public_created_backrank_scan as scan
    import chess_coach.ops_opening_profile as cli

    games = _games()
    root = tmp_path / "public-anchored-backrank"
    planning, data = root / ".runtime" / "planning", root / ".runtime" / "data"
    planning.mkdir(parents=True, mode=0o700)
    data.mkdir(mode=0o700)
    db_path = data / "synthetic.sqlite"
    with monkeypatch.context() as patch:
        patch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        db = Database(db_path)
        db.initialize()
        import_snapshot(db)
        owned = games[0][0]
        owned.headers.update(
            White="synthetic peer", Black="learner", UTCDate="2026.01.02", UTCTime="12:06:00"
        )
        ingest_pgn(db, str(owned))
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        position_id = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=2", (game_id,)
        ).fetchone()[0]
        classify_game(db, game_id, version=VERSION, source_url=SOURCE)
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        owned.headers.update(White="Peer 0-1100", Black="Reference 0-1200")
        text = "\n\n".join(str(game) for game, _ in games)
        noise = base64.b64encode(random.Random(1108).randbytes(1_400_000)).decode()
        compressed = subprocess.run(
            ["/usr/bin/zstd", "-q", "-c"],
            input=(text + "\n\n{" + noise).encode(),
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
                    "ETag": '"synthetic-anchored-backrank"',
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
        args = [
            "opening-profile",
            "--project-root",
            str(root),
            "--game-id",
            str(game_id),
            "--position-id",
            str(position_id),
            "--alternative",
            "d7d6",
            "--reference",
            "recent",
        ]
        for window in ("continuation", "initial"):
            patch.setattr(
                sys,
                "argv",
                [
                    *args,
                    "--prepare-public",
                    "--proof-kind",
                    "anchored_backrank",
                    "--fork-window",
                    window,
                ],
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cli.main()
            prepared = json.loads(output.getvalue())
            policy = prepared["anchored_backrank_policy"]
            assert policy["origin"] == "anchored_preexisting" and policy["operation"] == "prevent"
            assert "created_backrank_policy" not in prepared
            assert (policy["observer_node_limit"], policy["observer_reply_limit"]) == (6000, 100)
            assert (policy["judge_node_limit"], policy["judge_reply_limit"]) == (100, 100)
            if window == "continuation":
                assert all(
                    not branch["examples"] and branch["preparation_incomplete"]
                    for branch in prepared["branches"].values()
                )
                continue
            for label, source_game in (("played", games[0]), ("alternative", games[2])):
                branch = prepared["branches"][label]
                assert branch["eligible"] == branch["selected"] == branch["supported"] == 2
                assert branch["unknown_observations"] > 0 and branch["censored"] == 0
                assert {value["observer"]["outcome"] for value in branch["examples"]} == {
                    "allows",
                    "avoids",
                }
                for value in branch["examples"]:
                    assert value["ply"] == 34 and value["side_to_move"] == "black"
                    board = chess.Board()
                    for move in source_game[1][:33]:
                        board.push_uci(move)
                    assert value["fen"] == board.fen(en_passant="fen", promoted=True)
                    assert value["history_hash"] == history_hash(board)
                    observer = value["observer"]
                    assert observer["origin"] == "anchored_preexisting"
                    assert "d1d8" in observer["pre_move_candidates"]
                    assert len(observer["alternatives"]) == board.legal_moves.count()
                    assert observer["anchors"]
                    contrast = "correct" if observer["outcome"] == "allows" else "incorrect"
                    assert any(v["status"] == contrast for v in value["alternatives"])
                    recorded = value["recorded_verdict"]
                    assert recorded["reason"] == (
                        "opponent_immediate_checkmate"
                        if observer["outcome"] == "allows"
                        else "no_immediate_checkmate_reply"
                    )
                    if observer["outcome"] == "allows":
                        assert recorded["mate_reply"]["uci"] == "d1d8"
                    for verdict in [recorded, *value["alternatives"]]:
                        if "legal_replies" not in verdict:
                            continue
                        position = board.copy(stack=True)
                        position.push_uci(verdict["move"])
                        assert set(verdict["legal_replies"]) == {
                            m.uci() for m in position.legal_moves
                        }
                        assert verdict["replies_scanned"] == len(verdict["legal_replies"])
                    assert (
                        value["source_identity"]
                        and value["history_sha256"]
                        and value["record_hash"]
                    )

        def forbidden(*_args, **_kwargs):
            pytest.fail("proof, engine, provider, or learning on private read")

        with patch.context() as read:
            read.setattr(scan, "observe", forbidden)
            read.setattr(example, "judge", forbidden)
            read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
            read.setattr(httpx.Client, "send", forbidden)
            read.setattr(mastery, "update_mastery", forbidden)
            read.setattr(objective_worker, "process", forbidden)
            read.setattr(sys, "argv", [*args, "--proof-kind", "anchored_backrank"])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cli.main()
            assert (
                json.loads(output.getvalue())["public_preparation"]["anchored_backrank_status"]
                == "prepared"
            )
            app = create_app(
                db_path=db_path,
                project_root=root,
                subject="learner",
                actor="fixture",
                corpus="test",
                login="fixture",
                origin="https://coach.invalid",
            )
            route = f"/repertoire/games/{game_id}/openings/{position_id}/profile"
            client = app.test_client()
            assert client.get(route, base_url="https://coach.invalid").status_code == 403
            query = {
                "reference": "recent",
                "alternative": "d7d6",
                "proof_kind": "anchored_backrank",
            }
            page = client.get(
                route,
                query_string=query,
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert page.status_code == 200 and b"Public anchored back-rank example" in page.data
            prefix_path = planning / PREFIX_NAME
            original = prefix_path.read_bytes()
            artifacts = {
                p: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in planning.glob("opening-public-proof-*.json")
            }
            prefix_path.chmod(0o600)
            try:
                with prefix_path.open("r+b") as stream:
                    stream.write(bytes([original[0] ^ 1]))
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    cli.main()
                assert json.loads(output.getvalue())["public_preparation"] is None
                stale = client.get(
                    route,
                    query_string=query,
                    base_url="https://coach.invalid",
                    headers={"Tailscale-User-Login": "fixture"},
                )
                assert (
                    stale.status_code == 200
                    and b"No current anchored back-rank preparation" in stale.data
                )
            finally:
                with prefix_path.open("r+b") as stream:
                    stream.write(original[:1])
                prefix_path.chmod(0o400)
            assert prefix_path.read_bytes() == original
            restored = client.get(
                route,
                query_string=query,
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert (
                restored.status_code == 200
                and b"Public anchored back-rank example" in restored.data
            )
            assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in artifacts} == artifacts
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before
