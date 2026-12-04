"""Pin observations retain their current source and stay outside mastery."""

import sys
from datetime import UTC, datetime

import chess
import chess.engine
import chess.pgn

from chess_coach.db import Database
from chess_coach.evidence_review import inspect_evidence, review_evidence
from chess_coach.ingest import ingest_pgn
from chess_coach.mastery_eligibility import eligible_contexts
from chess_coach.pin_pipeline import process_decision
from chess_coach.pipeline_config import PipelineConfig
from chess_coach.pipeline_inputs import engine_identity, game_input
from chess_coach.pipeline_work import run_analysis
from chess_coach.web import create_app


class Engine:
    def __init__(self):
        self.id = {"name": "synthetic"}
        self.options = {}

    def configure(self, settings):
        pass

    def analyse(self, board, limit, multipv, root_moves=None):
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


def test_source_review_and_closed_mastery(tmp_path, monkeypatch):
    _public_pin_index_workflow(tmp_path, monkeypatch)
    _public_pin_prevention_workflow(tmp_path, monkeypatch)
    _branch_target_workflow(tmp_path, monkeypatch)
    board = chess.Board("2k5/3r1N2/N1n1B2p/3P4/1R6/8/8/1R1K4 w - - 0 1")
    game = chess.pgn.Game()
    game.setup(board)
    game.headers.update(
        {
            "White": "fixture_learner",
            "Black": "fixture_opponent",
            "Result": "*",
            "UTCDate": "2026.01.01",
            "UTCTime": "12:00:00",
        }
    )
    node = game.add_variation(board.parse_uci("b4c4"))
    board.push_uci("b4c4")
    node.add_variation(board.parse_uci("h6h5"))
    path = tmp_path / "pin.sqlite"
    db = Database(path)
    db.initialize()
    ingest_pgn(db, str(game))
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda _: Engine())
    config = PipelineConfig(
        learner="fixture_learner", engine_path=sys.executable, nodes=100, deep_enabled=False
    )
    assert (
        run_analysis(db, 1, game_input(db, 1), config, engine_identity(sys.executable))["status"]
        == "complete"
    )
    result = process_decision(db, 1, "fixture_learner", "execute")
    assert result["outcome"] == "success"
    evidence_id = result["evidence_ids"][0]
    detail = inspect_evidence(db, evidence_id)
    assert detail["pin_source_currentness"] == "current"
    assert detail["pin_explanation"]["proof"]["san"] == "Rc4"
    assert process_decision(db, 1, "fixture_learner", "execute")["replayed"]
    db.connection.execute(
        "UPDATE mapping_runs SET mapper_version=? WHERE id=?", ("spoof", result["mapping_run_id"])
    )
    db.connection.commit()
    assert inspect_evidence(db, evidence_id)["pin_source_currentness"] == "stale"
    db.connection.execute(
        "UPDATE mapping_runs SET mapper_version=? WHERE id=?", ("1.0.1", result["mapping_run_id"])
    )
    db.connection.commit()
    assert inspect_evidence(db, evidence_id)["pin_source_currentness"] == "current"
    review_evidence(db, evidence_id, decision="accept", actor="fixture_reviewer")
    eligible, excluded = eligible_contexts(
        db, "fixture_learner", "absolute_pin", "execute", datetime.now(UTC)
    )
    assert not eligible and excluded["pin_family_unvalidated"] == 1
    app = create_app(
        db_path=path,
        subject="fixture_learner",
        actor="fixture_reviewer",
        corpus="test",
        login="fixture-login",
        origin="https://coach.invalid",
    )
    page = app.test_client().get(
        f"/evidence/{evidence_id}",
        base_url="https://coach.invalid",
        headers={"Tailscale-User-Login": "fixture-login"},
    )
    assert page.status_code == 200 and b"Pin source: current" in page.data and b"Rc4" in page.data
    db.connection.execute(
        "UPDATE decision_analysis_lines SET score_value=score_value+1 WHERE position_id=1"
    )
    db.connection.commit()
    assert inspect_evidence(db, evidence_id)["pin_source_currentness"] == "stale"


def test_bounded_worker_publishes_relative_prevention_and_browser_explanation(
    tmp_path, monkeypatch
):
    from chess_coach.pin_worker import process_pins

    board = chess.Board("7k/5p2/8/8/8/4r3/4R2K/4Q3 w - - 0 1")
    game = chess.pgn.Game()
    game.setup(board)
    game.headers.update(
        {
            "White": "fixture_learner",
            "Black": "fixture_opponent",
            "Result": "*",
            "UTCDate": "2026.01.01",
            "UTCTime": "12:00:00",
        }
    )
    node = game.add_variation(board.parse_uci("e2f2"))
    board.push_uci("e2f2")
    node.add_variation(board.parse_uci("e3e1"))
    path = tmp_path / "pin-defense.sqlite"
    db = Database(path)
    db.initialize()
    ingest_pgn(db, str(game))
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda _: Engine())
    config = PipelineConfig(
        learner="fixture_learner", engine_path=sys.executable, nodes=100, deep_enabled=False
    )
    assert (
        run_analysis(db, 1, game_input(db, 1), config, engine_identity(sys.executable))["status"]
        == "complete"
    )
    from chess_coach.pin_plan import report as pin_report

    assert process_pins(db, config, "prevent")["outcomes"]["failure"] == 1
    assert pin_report(db, "fixture_learner")["source"] is None

    # Same geometry in separate dated games: one further miss and one defense.
    for date, first, reply in (
        ("2026.01.02", "e2f2", "e3e1"),
        ("2026.01.03", "e2e3", "h8g8"),
    ):
        other = chess.pgn.Game()
        other_board = chess.Board("7k/5p2/8/8/8/4r3/4R2K/4Q3 w - - 0 1")
        other.setup(other_board)
        other.headers.update(
            {
                "White": "fixture_learner",
                "Black": "fixture_opponent",
                "Result": "*",
                "UTCDate": date,
                "UTCTime": "12:00:00",
            }
        )
        node = other.add_variation(other_board.parse_uci(first))
        other_board.push_uci(first)
        node.add_variation(other_board.parse_uci(reply))
        ingest_pgn(db, str(other))
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        assert (
            run_analysis(
                db, game_id, game_input(db, game_id), config, engine_identity(sys.executable)
            )["status"]
            == "complete"
        )
    report = process_pins(db, config, "prevent")
    assert report["outcomes"]["failure"] == 1
    assert report["outcomes"]["success"] == 1

    from chess_coach.recurrence_cursor import MAX_ID
    from chess_coach.recurrence_sources import evidence as recurrence_evidence

    def outcomes(**options):
        rows, _ = recurrence_evidence(
            db, "fixture_learner", "relative_pin", "prevent", MAX_ID, **options
        )
        return [row["outcome"] for row in rows]

    assert outcomes(failure_only=True) == ["failure", "failure"]
    assert outcomes(outcome="success") == ["success"]
    assert outcomes(failure_only=True, outcome="success") == ["failure", "failure"]
    selected = pin_report(db, "fixture_learner")["source"]
    assert selected and selected["repeated_miss"] and selected["games"] == 2
    row = db.connection.execute(
        "SELECT id FROM evidence_mappings WHERE skill=? AND operation=?",
        ("relative_pin", "prevent"),
    ).fetchone()
    evidence = inspect_evidence(db, row["id"])
    assert evidence["pin_source_currentness"] == "current"
    assert evidence["pin_explanation"]["proof"]["san"] == "Rxe1"
    review_evidence(db, row["id"], decision="accept", actor="fixture_reviewer")
    eligible, excluded = eligible_contexts(
        db, "fixture_learner", "relative_pin", "prevent", datetime.now(UTC)
    )
    assert not eligible and excluded["pin_family_unvalidated"] == 1
    app = create_app(
        db_path=path,
        subject="fixture_learner",
        actor="fixture_reviewer",
        corpus="test",
        login="fixture-login",
        origin="https://coach.invalid",
    )
    evidence_id = row["id"]
    page = app.test_client().get(
        f"/evidence/{evidence_id}",
        base_url="https://coach.invalid",
        headers={"Tailscale-User-Login": "fixture-login"},
    )
    assert page.status_code == 200
    assert b"Pin source: current" in page.data and b"Rxe1" in page.data and b"Rxe3" in page.data

    from chess_coach.objective_worker import process
    from tests.test_unified_sessions import token

    client = app.test_client()
    headers = {"Tailscale-User-Login": "fixture-login"}
    base = "https://coach.invalid"
    plan = client.get("/plan", base_url=base, headers=headers)
    assert b"/plan/pin-defense" in plan.data
    choice = client.get("/plan/pin-defense", base_url=base, headers=headers)
    assert b"matching missed defense" in choice.data and b"pins your piece" in choice.data
    assert client.get("/plan/pin-defense", base_url=base).status_code == 403
    start = client.post(
        "/unified/start",
        base_url=base,
        headers=headers | {"Origin": base},
        data={
            "csrf": token(choice, "csrf"),
            "source_type": "own-game",
            "version": token(choice, "version"),
            "key": token(choice, "key"),
        },
    )
    assert start.status_code == 303
    practice = client.get(start.headers["Location"], base_url=base, headers=headers)
    assert b"Remove the named pinner" in practice.data
    move = client.post(
        "/unified/move",
        base_url=base,
        headers=headers | {"Origin": base},
        data={
            "csrf": token(practice, "csrf"),
            "attempt": token(practice, "attempt"),
            "event": token(practice, "event"),
            "move": "e2e3",
        },
    )
    assert move.status_code == 303
    assert process(db, "fixture_learner")["outcomes"] == {"correct": 1}
    result = client.get(move.headers["Location"], base_url=base, headers=headers)
    assert b"stated bounded pin defense is verified" in result.data

    # A rejected miss cannot support a repeated-miss claim; the success is a rehearsal.
    review_evidence(db, selected["evidence_id"], decision="reject", actor="fixture_reviewer")
    fallback = pin_report(db, "fixture_learner")["source"]
    assert fallback and not fallback["repeated_miss"]
    assert (
        b"Diagnostic rehearsal"
        in client.get("/plan/pin-defense", base_url=base, headers=headers).data
    )

    # Reimports of the same game do not create recurrence, and pin policies stay distinct.
    from copy import deepcopy

    from chess_coach.objective_pin_prevent_contract import VERSION
    from chess_coach.objective_pin_prevent_source import resolve
    from chess_coach.pin_plan_pattern import pattern
    from chess_coach.pin_plan_select import select

    snapshot = resolve(db, VERSION, fallback["key"], "fixture_learner")
    item = {
        "id": fallback["evidence_id"],
        "game_key": "same-game",
        "outcome": "success",
        "version": snapshot["provenance"]["mapper_version"],
    }
    assert select({"pattern": [(item, snapshot), (item, snapshot)]}) is None
    other = deepcopy(snapshot)
    other["provenance"]["pin_prevention"]["kind"] = "absolute_pin"
    assert pattern(snapshot, item) != pattern(other, item)
    other = deepcopy(snapshot)
    other["provenance"]["pin_witness"]["mode"] = "pinned_capture"
    assert pattern(snapshot, item) != pattern(other, item)

    # A source that goes stale cannot sustain a recurrence or erase the prior attempt.
    before = db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[0]
    db.connection.execute(
        "UPDATE mapping_runs SET mapper_version='stale' WHERE id="
        "(SELECT mapping_run_id FROM evidence_mappings WHERE id=?)",
        (fallback["evidence_id"],),
    )
    db.connection.commit()
    assert pin_report(db, "fixture_learner")["source"] is None
    assert db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[0] == before

    # A crowded absolute-miss bucket cannot starve relative misses or rehearsals.
    from contextlib import nullcontext
    from types import SimpleNamespace

    import chess_coach.pin_plan_candidates as pin_candidates

    buckets = {}
    next_id = 1000
    for outcome in ("failure", "success"):
        for skill in ("absolute_pin", "relative_pin"):
            count = 25 if (outcome, skill) == ("failure", "absolute_pin") else 2
            rows = []
            for _ in range(count):
                next_id += 1
                rows.append(
                    {
                        "id": next_id,
                        "game_key": str(next_id),
                        "outcome": outcome,
                        "skill": skill,
                        "family": "pin-prevent-mapper",
                    }
                )
            buckets[(outcome, skill)] = rows

    def fake_evidence(_db, _learner, skill, _operation, _before, *, outcome, limit):
        return buckets[(outcome, skill)][:limit], False

    def fake_consider(_db, _learner, row, _sources, cache, _parts, excluded, *_dates):
        if len(cache) >= 20:
            excluded["game replay limit"] += 1
            return None
        cache[row["id"]] = True
        return row

    monkeypatch.setattr(pin_candidates, "evidence", fake_evidence)
    monkeypatch.setattr(pin_candidates, "consider", fake_consider)
    budget = SimpleNamespace(scope=lambda **_kwargs: nullcontext())
    ranked, limited, _ = pin_candidates.candidates(None, "fixture_learner", budget)
    first = ranked[:12]
    assert limited and len(ranked) == 20
    assert {(x["outcome"], x["skill"]) for x in first} == set(buckets)
    relative = [x for x in first if x["skill"] == "relative_pin"]
    selection = select({"matching": [(x, snapshot) for x in relative]})
    assert selection and selection["repeated_miss"]
    successes = [x for x in relative if x["outcome"] == "success"]
    selection = select({"matching": [(x, snapshot) for x in successes]})
    assert selection and not selection["repeated_miss"]


def _public_pin_prevention_workflow(tmp_path, monkeypatch):
    """Check both prevention origins without treating setup as public history."""
    import base64
    import contextlib
    import hashlib
    import io
    import json
    import random
    import subprocess
    import time

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.objective_pin_prevent_created as created_judge
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_pin_prevent_created as created_observer
    import chess_coach.opening_public_pin_prevent_scan as prevention_scan
    import chess_coach.ops_opening_profile as profile_cli
    from chess_coach.fact_fingerprint import canonical, digest
    from chess_coach.objective_pin_prevent_origin import _created
    from chess_coach.objective_short_history import history_hash
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_profile_cli_report import report
    from chess_coach.opening_public_pin_prevent_contract import qualify
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot
    from chess_coach.opening_storage import position_key
    from chess_coach.pin_scan import scan

    # This is the existing pure created-pin setup, not a public game.
    setup = chess.Board("4r3/b1p3k1/Bpnppppp/8/8/8/8/7K b - - 0 1")
    before_fen, before_stack = setup.fen(en_passant="fen"), tuple(setup.move_stack)
    bad, good = setup.parse_uci("g7h8"), setup.parse_uci("e8h8")
    after = setup.copy(stack=True)
    after.push(bad)
    found = scan(after)
    threat = next(proof for proof in found["proven"] if proof["move"] == "a6b5")
    named = _created(setup, threat, bad, good)
    started = time.monotonic()
    qualified = qualify(setup, named, bad, good, started, started + 20)
    assert qualified is not None and qualified["origin"] == "created"
    assert qualified["bad"]["proof"] == threat and qualified["good"]["uci"] == good.uci()

    # Exercise an unresolved guard with the same real bad-pin witness.
    guard_calls = {"count": 0}

    def unresolved_guard(*_args, **_kwargs):
        guard_calls["count"] += 1
        return False

    def within():
        if time.monotonic() >= deadline:
            raise TimeoutError("fixture deadline")

    deadline = time.monotonic() + 20
    with monkeypatch.context() as unresolved:
        unresolved.setattr(created_judge, "_safe", unresolved_guard)
        unresolved.setattr(created_observer, "roots", lambda *_args: [bad, good])
        candidate, checked, incomplete = created_observer.inspect(
            setup, bad, time.monotonic(), deadline, within, lambda: None
        )
    assert guard_calls["count"] and checked == 2 and candidate is None and incomplete
    assert setup.fen(en_passant="fen") == before_fen and tuple(setup.move_stack) == before_stack
    started = time.monotonic()
    wrong = {**named, "rear": "a8"}
    assert qualify(setup, wrong, bad, good, started, started + 20) is None
    unknown = chess.Board(setup.fen().replace(" 0 1", " 7 1"))
    assert qualify(unknown, named, bad, good, started, started + 20) is None
    with pytest.raises(TimeoutError):
        qualify(setup, named, bad, good, time.monotonic() - 2, time.monotonic() - 1)

    histories = (
        "d4 d5 Nf3 Nf6 h3 e6 Ng1 h6 a3 g6 a4 Bg7 b3 Kf8 Bg5 Ne4 Bxd8",
        "d4 Nf6 Nf3 d5 h3 e6 Ng1 h6 a3 g6 a4 Bg7 b3 Kf8 Bg5 Ne4 Bxd8",
    )

    def game(text, white, black):
        board = chess.Board()
        for san in text.split():
            board.push_san(san)
        value = chess.pgn.Game.from_board(board)
        value.headers.update(
            Event="Rated Blitz game",
            White=white,
            Black=black,
            Result="1-0",
            Date="2026.10.01",
            UTCDate="2026.10.01",
            UTCTime="12:06:00",
            TimeControl="600+0",
            WhiteElo="1650",
            BlackElo="1700",
        )
        return board, value

    # The original setup permits the king to recapture the exposed bishop.
    from chess_coach.opening_public_pin_prevent_existing import _named
    from chess_coach.pin_existing import existing

    old_board, _ = game("d4 d5 Nf3 Nf6 h3 e6 Ng1 h6 Bg5 Ne4 Bxd8", "Peer", "Reference")
    assert chess.Move.from_uci("e8d8") in old_board.legal_moves
    old_board.pop()
    old_board.pop()
    old_bad = old_board.parse_uci("f6e4")
    old_good = old_board.parse_uci("h6g5")
    pins = existing(old_board)
    attacker, old_pin = next(
        (attacker, pin)
        for attacker, pin in pins
        if attacker == chess.G5 and pin["pinned"] == chess.F6 and pin["rear"] == chess.D8
    )
    old_named = _named(attacker, old_pin, old_bad, old_good)
    started = time.monotonic()
    assert qualify(old_board, old_named, old_bad, old_good, started, started + 20) is None

    # Both replacement source games must leave no legal recapture on d8.
    for history in histories:
        completed, _ = game(history, "Peer", "Reference")
        assert not any(move.to_square == chess.D8 for move in completed.legal_moves)

    root = tmp_path / "public-pin-prevention"
    planning, data = root / ".runtime" / "planning", root / ".runtime" / "data"
    planning.mkdir(parents=True, mode=0o700)
    data.mkdir(mode=0o700)
    db_path = data / "synthetic.sqlite"
    with monkeypatch.context() as patch:
        patch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        db = Database(db_path)
        db.initialize()
        import_snapshot(db)
        _, owned = game(histories[0], "synthetic peer", "learner")
        ingest_pgn(db, str(owned))
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        position_id = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=2", (game_id,)
        ).fetchone()[0]
        classify_game(db, game_id, version=VERSION, source_url=SOURCE)
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        public = [
            str(game(line, f"Peer {n}", f"Reference {n}")[1]) for n, line in enumerate(histories)
        ]
        noise = base64.b64encode(random.Random(792).randbytes(1_400_000)).decode()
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
                    "ETag": '"synthetic-pin-prevention"',
                },
                content=prefix,
                request=request,
            )

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            acquire(root, "learner", client=client)
        assert build_recent(root, "learner")["accepted"] == 2
        assert build_history(root, "learner")["accepted"] == 2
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
            "g8f6",
            "--reference",
            "recent",
            "--proof-kind",
            "pin_prevention",
        ]
        assert (
            report(
                root, "learner", game_id, position_id, "g8f6", "recent", proof_kind="pin_prevention"
            )["public_preparation"]
            is None
        )
        patch.setattr(sys, "argv", [*args, "--prepare-public"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            profile_cli.main()
        prepared = json.loads(output.getvalue())
        assert prepared["version"] == "public-opening-pin-prevention-v1"
        assert prepared["reference"]["license"] == "CC0-1.0"
        assert prepared["reference"]["source_sha256"] == hashlib.sha256(prefix).hexdigest()
        assert prepared["pin_prevention_policy"]["root_limit_per_role"] == 8
        for label, branch in prepared["branches"].items():
            assert set(branch["origins"]) == {"existing", "created"}
            item = branch["origins"]["existing"]
            assert item["eligible"] == item["selected"] == item["supported"] == 1
            value = item["example"]
            original, _ = game(
                {"played": histories[0], "alternative": histories[1]}[label], "Peer", "Reference"
            )
            moves = [move.uci() for move in original.move_stack]
            board = chess.Board()
            for uci in moves[: value["ply"] - 1]:
                board.push_uci(uci)
            assert value["history_hash"] == history_hash(board)
            assert value["full_history_sha256"] == digest(canonical(moves))
            assert value["recorded_uci"] == moves[value["ply"] - 1]
            assert value["proof"]["bad"]["uci"] == "f6e4"
            assert value["proof"]["good"]["uci"] == "h6g5"
            assert value["proof"]["named"]["attacker"] == "g5"
            assert value["proof"]["named"]["pinned"] == "f6"
            assert value["proof"]["named"]["rear"] == "d8"
            assert value["recorded_is_bad"] and not value["recorded_is_good"]
            from chess_coach.opening_integrated_example import example as compact_example

            compact = compact_example(value)
            assert compact["proof"]["origin"] == "existing"
            assert compact["proof"]["named"]["attacker"] == "g5"
            assert compact["proof"]["named"]["pinned"] == "f6"
            assert compact["proof"]["named"]["rear"] == "d8"
            assert compact["proof"]["bad"]["uci"] == "f6e4"
            assert compact["proof"]["good"]["uci"] == "h6g5"
            assert branch["origins"]["created"]["status"] in {"prepared", "incomplete"}

        # A deadline after a genuine independently checked proof retains it.
        saved = prepared["branches"]["played"]["origins"]["existing"]["example"]
        original, _ = game(histories[0], "Peer", "Reference")
        moves = [move.uci() for move in original.move_stack]
        replay, rows = chess.Board(), []
        for ply, uci in enumerate(moves[: saved["ply"] - 1], 1):
            move = replay.parse_uci(uci)
            rows.append((ply, position_key(replay), uci, replay.san(move)))
            replay.push(move)
        recorded = replay.parse_uci(saved["recorded_uci"])
        attribution = {key: saved[key] for key in ("source", "record", "record_hash")}
        original_observer = prevention_scan.existing
        armed = {"value": False}
        started = time.monotonic()

        def expire_after_real(*arguments):
            result = original_observer(*arguments)
            armed["value"] = result[0] is not None
            return result

        def within():
            if armed["value"] or time.monotonic() >= started + 20:
                raise TimeoutError("fixture deadline after checked proof")

        with patch.context() as interrupted:
            interrupted.setattr(prevention_scan, "existing", expire_after_real)
            partial = prevention_scan.scan(
                attribution,
                saved["source_identity"],
                moves,
                rows,
                [(saved["ply"], replay, recorded)],
                False,
                "existing",
                started,
                started + 20,
                within,
                lambda: None,
            )
        assert armed["value"] and partial["interrupted"]
        assert partial["preparation_incomplete"] and partial["example"]["proof"] == saved["proof"]

        def forbidden(*_args, **_kwargs):
            pytest.fail("proof, engine, provider, or learning on private read")

        with patch.context() as read:
            read.setattr(prevention_scan, "existing", forbidden)
            read.setattr(prevention_scan, "created", forbidden)
            read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
            read.setattr(httpx.Client, "send", forbidden)
            read.setattr(mastery, "update_mastery", forbidden)
            read.setattr(objective_worker, "process", forbidden)
            shown = report(
                root, "learner", game_id, position_id, "g8f6", "recent", proof_kind="pin_prevention"
            )["public_preparation"]
            assert shown["branches"] == prepared["branches"]
            read.setattr(sys, "argv", args)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            assert json.loads(output.getvalue())["public_preparation"] == shown
            missing = report(
                root,
                "learner",
                game_id,
                position_id,
                "g8f6",
                "recent",
                proof_kind="pin_prevention",
                fork_window="continuation",
            )
            assert missing["public_preparation"] is None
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
            query = {"reference": "recent", "alternative": "g8f6", "proof_kind": "pin_prevention"}
            client = app.test_client()
            assert (
                client.get(route, base_url="https://coach.invalid", query_string=query).status_code
                == 403
            )
            page = client.get(
                route,
                base_url="https://coach.invalid",
                query_string=query,
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert page.status_code == 200 and "no-store" in page.headers["Cache-Control"]
            assert page.data.count(b"Public named pin example") == 2
            prefix_path = planning / PREFIX_NAME
            saved = prefix_path.read_bytes()
            prefix_path.chmod(0o600)
            try:
                with prefix_path.open("r+b") as stream:
                    stream.write(bytes([saved[0] ^ 1]))
                stale = report(
                    root,
                    "learner",
                    game_id,
                    position_id,
                    "g8f6",
                    "recent",
                    proof_kind="pin_prevention",
                )
                assert stale["public_preparation"] is None
            finally:
                with prefix_path.open("r+b") as stream:
                    stream.write(saved[:1])
                prefix_path.chmod(0o400)
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before


def _public_pin_index_workflow(tmp_path, monkeypatch):
    """Qualify both public pin branches on independently retained original histories."""
    import base64
    import contextlib
    import hashlib
    import io
    import json
    import random
    import subprocess

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_pin_game as pin_game
    import chess_coach.ops_opening_profile as profile_cli
    from chess_coach.fact_fingerprint import canonical, digest
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot

    histories = (
        "e4 e5 Qh5 Nf6 Nc3 Nxh5 d3 Qh4 b3 Nf6 Bf4 Qh6 Bg3 Nc6 h3 a6 "
        "Be2 b6 f3 g6 a4 Ra7 h4 Rb7 Bh2 Rb8 g3 Ra8 Rb1 Bb4",
        "e4 e5 Qh5 Nc6 Nc3 Nf6 d3 Nxh5 b3 Qh4 Bf4 Nf6 Bg3 Qh6 h3 a6 "
        "Be2 b6 f3 g6 a4 Ra7 h4 Rb7 Bh2 Rb8 g3 Ra8 Rb1 Bb4",
    )
    games = []
    for index, history in enumerate(histories):
        board = chess.Board()
        for san in history.split():
            board.push_san(san)
        assert len(board.move_stack) == 30
        game = chess.pgn.Game.from_board(board)
        game.headers.update(
            Event="Rated Blitz game",
            White=f"Peer {index}-{1100 + index}",
            Black=f"Reference {index}-{1200 + index}",
            Result="0-1",
            Date="2026.10.01",
            TimeControl="600+0",
            WhiteElo="1650",
            BlackElo="1700",
        )
        games.append((game, [move.uci() for move in board.move_stack]))
    root = tmp_path / "public-pin-execution"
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
            "SELECT id FROM positions WHERE game_id=? AND ply=4", (game_id,)
        ).fetchone()[0]
        classify_game(db, game_id, version=VERSION, source_url=SOURCE)
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        owned.headers.update(White="Peer 0-1100", Black="Reference 0-1200")
        text = "\n\n".join(str(game) for game, _ in games)
        noise = base64.b64encode(random.Random(791).randbytes(1_400_000)).decode()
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
                    "ETag": '"synthetic-pin"',
                },
                content=prefix,
                request=request,
            )

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            acquire(root, "learner", client=client)
        assert build_recent(root, "learner")["accepted"] == 2
        assert build_history(root, "learner")["accepted"] == 2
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
            "b8c6",
            "--reference",
            "recent",
        ]
        for window in ("continuation", "initial"):
            patch.setattr(
                sys,
                "argv",
                [*args, "--prepare-public", "--proof-kind", "pin", "--fork-window", window],
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            prepared = json.loads(output.getvalue())
            policy = prepared["pin_policy"]
            assert (
                policy["producer"],
                policy["mapper"],
                policy["pin_version"],
                policy["operation"],
            ) == ("pin-execute", "pin-execute-mapper", "1.0.1", "execute")
            assert policy["verifier"] == "pin-execution-verifier-v1"
            assert policy["objective"] == "pin-execution-objective-v1"
            assert policy["goal"] == "execute_named_pin" and policy["scope"] == "pin-execute-v1"
            assert prepared["reference"]["license"] == "CC0-1.0"
            assert prepared["reference"]["source_sha256"] == hashlib.sha256(prefix).hexdigest()
            if window == "continuation":
                assert all(
                    b["example"] is None
                    and b["ended_before_window"] == 1
                    and b["status"] == "incomplete"
                    for b in prepared["branches"].values()
                )
                continue
            for label, (_, moves) in zip(("played", "alternative"), games, strict=True):
                branch = prepared["branches"][label]
                assert branch["eligible"] == branch["selected"] == branch["supported"] == 1
                assert branch["short_records"] == 1 and branch["preparation_incomplete"]
                example = branch["example"]
                assert example["recorded"] and example["candidate_san"] == "Bb4"
                assert example["side_to_move"] == "black" and example["pinner_piece"] == "bishop"
                assert example["full_history_sha256"] == digest(canonical(moves))
                assert example["history_sha256"] == digest(canonical(moves[: example["ply"] - 1]))
                assert example["source_identity"] and example["record_hash"]
                board = chess.Board()
                for uci in moves[: example["ply"] - 1]:
                    board.push_uci(uci)
                assert example["fen"] == board.fen(en_passant="fen", promoted=True)
                board.push_uci(example["candidate_uci"])
                proof = example["proof"]
                assert proof["type"] == "absolute_pin" and proof["legal_replies"] == 15
                assert {w["reply"] for w in proof["branches"]} == {
                    m.uci() for m in board.legal_moves
                }
                for witness in proof["branches"]:
                    child = board.copy(stack=True)
                    child.push_uci(witness["reply"])
                    assert chess.Move.from_uci(witness["capture"]) in child.legal_moves
                    child.push_uci(witness["capture"])
                    assert child.is_checkmate() == witness["mate"]
        _public_pin_coverage_and_interruption(root, db_path, game_id, position_id, patch)

        def forbidden(*_args, **_kwargs):
            pytest.fail("proof, engine, provider, or learning on private read")

        with patch.context() as read:
            read.setattr(pin_game, "pin_proof", forbidden)
            read.setattr(pin_game, "pins", forbidden)
            read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
            read.setattr(httpx.Client, "send", forbidden)
            read.setattr(mastery, "update_mastery", forbidden)
            read.setattr(objective_worker, "process", forbidden)
            read.setattr(sys, "argv", [*args, "--proof-kind", "pin"])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            shown = json.loads(output.getvalue())["public_preparation"]
            assert shown["pin_status"] == "prepared"
            assert all(b["supported"] == 1 for b in shown["branches"].values())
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
            query = {"reference": "recent", "alternative": "b8c6", "proof_kind": "pin"}
            page = client.get(
                route,
                query_string=query,
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert page.status_code == 200 and page.data.count(b"Public source example") == 2
            assert b"Black played Bb4" in page.data and b"pins the" in page.data
            prefix_path = planning / PREFIX_NAME
            original_prefix = prefix_path.read_bytes()
            artifacts = {
                p: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in planning.glob("opening-public-proof-*.json")
            }
            prefix_path.chmod(0o600)
            try:
                with prefix_path.open("r+b") as stream:
                    stream.write(bytes([original_prefix[0] ^ 1]))
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    profile_cli.main()
                assert json.loads(output.getvalue())["public_preparation"] is None
                stale = client.get(
                    route,
                    query_string=query,
                    base_url="https://coach.invalid",
                    headers={"Tailscale-User-Login": "fixture"},
                )
                assert stale.status_code == 200 and b"No current pin preparation" in stale.data
            finally:
                with prefix_path.open("r+b") as stream:
                    stream.write(original_prefix[:1])
                prefix_path.chmod(0o400)
            assert prefix_path.read_bytes() == original_prefix
            assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in artifacts} == artifacts
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before


def _public_pin_coverage_and_interruption(root, db_path, game_id, position_id, patch):
    """Count known censored metadata before work and retain an actual earlier proof."""
    import time

    import chess_coach.opening_public_pin_game as pin_game
    from chess_coach.opening_profile_cli_db import private_database
    from chess_coach.opening_public_fork_later import bound
    from chess_coach.opening_public_pin import evaluate
    from chess_coach.opening_public_pin_coverage import empty
    from chess_coach.opening_public_pin_policy import policy
    from chess_coach.opening_public_prevention_observe import ProofLimit
    from chess_coach.opening_public_proof_source import binding
    from chess_coach.style_schedule_budget import history_budget

    deadline = time.monotonic() + 20
    with private_database(root, "learner", database=db_path) as db:
        with history_budget(deadline=deadline):
            base, _ = binding(db, root, "learner", game_id, position_id, "b8c6", deadline)
        full = bound(root, "learner", deadline)
    selected = policy(base, full[1], "initial")
    context = {"matched_candidates": 2, "excluded_context": 0, "unknown_context": 0}
    metadata = [(1, 60, "{}"), (2, 61, "{}")]
    assert empty(context, metadata, False, selected)["censored"] == 2
    original = pin_game.pin_proof
    returned = []

    def interrupted(*args, **kwargs):
        if returned:
            raise ProofLimit()
        value = original(*args, **kwargs)
        if value:
            returned.append(value)
        return value

    with patch.context() as bounded:
        bounded.setattr(pin_game, "pin_proof", interrupted)
        start = time.monotonic()
        result, _, _ = evaluate(full[0], selected, start, start + 20)
    assert returned and result["played"]["example"]["proof"] == returned[0]
    assert result["alternative"]["proof_limit"]
    assert result["alternative"]["status"] == "incomplete"
    assert result["alternative"]["preparation_incomplete"]


def _branch_target_workflow(tmp_path, monkeypatch):
    """Join independent owned pin misses to an exact public branch occurrence."""
    import base64
    import contextlib
    import hashlib
    import io
    import json
    import random
    import subprocess

    import httpx
    import pytest

    import chess_coach.cli as cli
    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_branch_target_collector as target_collector
    import chess_coach.opening_fork_nomination_owned as legacy_owned
    import chess_coach.opening_public_pin_prevent_scan as public_scan
    import chess_coach.opening_public_proof_evaluate as public_evaluate
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_explore_view import report as explore_report
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_public_proof import prepare
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot

    short = "d4 d5 Nf3 Nf6 h3 e6 Ng1 h6 a3 g6 a4 Bg7 b3 Kf8 Bg5 Ne4 Bxd8"
    transposed = "Nf3 Nf6 Ng1 d5 d4 Ng8 Nf3 Nf6 h3 e6 Ng1 h6 a3 g6 a4 Bg7 b3 Kf8 Bg5 Ne4 Bxd8"
    anchor = "d4 d5 Nf3 Nf6 c4"

    def make_game(text, number, *, owned):
        board = chess.Board()
        for san in text.split():
            board.push_san(san)
        game = chess.pgn.Game.from_board(board)
        game.headers.update(
            Event="Rated Blitz game",
            White=f"synthetic opponent {number}",
            Black="learner" if owned else f"synthetic reference {number}",
            Result="1-0",
            Date=f"2026.10.{number:02d}",
            UTCDate=f"2026.10.{number:02d}",
            UTCTime="12:00:00",
            TimeControl="600+0",
            WhiteElo="1650",
            BlackElo="1700",
        )
        return game

    root = tmp_path / "source-bound-branch-targets"
    planning = root / ".runtime" / "planning"
    data = root / ".runtime" / "data"
    planning.mkdir(parents=True, mode=0o700)
    data.mkdir(mode=0o700)
    db_path = data / "synthetic.sqlite"
    with monkeypatch.context() as patch:
        patch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        patch.setenv("CHESS_DB", str(db_path))
        patch.setenv("CHESS_SUBJECT", "learner")
        db = Database(db_path)
        db.initialize()
        import_snapshot(db)
        games, evidence_ids, pin_positions = [], [], []
        patch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda *_args: Engine())
        config = PipelineConfig(
            learner="learner", engine_path=sys.executable, nodes=100, deep_enabled=False
        )
        for number, text, branch_ply, pin_ply in (
            (3, short, 4, 16),
            (2, transposed, 8, 20),
            (1, anchor, 4, None),
        ):
            ingest_pgn(db, str(make_game(text, number, owned=True)))
            game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
            classify_game(db, game_id, version=VERSION, source_url=SOURCE)
            analysis = run_analysis(
                db, game_id, game_input(db, game_id), config, engine_identity(sys.executable)
            )
            assert analysis["status"] == "complete"
            branch_id = db.connection.execute(
                "SELECT id FROM positions WHERE game_id=? AND ply=?", (game_id, branch_ply)
            ).fetchone()[0]
            if pin_ply is not None:
                pin_id = db.connection.execute(
                    "SELECT id FROM positions WHERE game_id=? AND ply=?", (game_id, pin_ply)
                ).fetchone()[0]
                pin_positions.append(pin_id)
                observed = process_decision(db, pin_id, "learner", "prevent")
                assert observed["outcome"] == "failure"
                evidence_id = observed["evidence_ids"][0]
                evidence_ids.append(evidence_id)
                review_evidence(db, evidence_id, decision="accept", actor="fixture")
            games.append((game_id, branch_id, branch_ply))

        records = [
            str(make_game(text, number, owned=False))
            for number, text in ((3, short), (2, transposed))
        ]
        noise = base64.b64encode(random.Random(809).randbytes(1_400_000)).decode()
        compressed = subprocess.run(
            ["/usr/bin/zstd", "-q", "-c"],
            input=("\n\n".join(records) + "\n\n{" + noise).encode(),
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
                    "ETag": '"synthetic-branch-targets"',
                },
                content=prefix,
                request=request,
            )

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            acquire(root, "learner", client=client)
        assert build_recent(root, "learner")["accepted"] == 2
        assert build_history(root, "learner")["accepted"] == 2
        for game_id, position_id, _ply in games[:2]:
            prepared = prepare(
                db, root, "learner", game_id, position_id, "b8c6", pin_prevention=True
            )
            assert prepared["branches"]["played"]["origins"]["existing"]["example"]
            assert prepared["pin_prevention_policy"]["window"] == "initial"

        def forbidden(*_args, **_kwargs):
            pytest.fail("proof, engine or learning invoked during read")

        patch.setattr(public_evaluate, "pin_prevention_evaluate", forbidden)
        patch.setattr(public_scan, "existing", forbidden)
        patch.setattr(public_scan, "created", forbidden)
        patch.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
        patch.setattr(mastery, "update_mastery", forbidden)
        patch.setattr(objective_worker, "process", forbidden)
        bounded_rows = target_collector.bounded_rows
        scanned = []

        def counted_rows(*args):
            rows, truncated = bounded_rows(*args)
            scanned.append((args[2], len(rows) + int(truncated)))
            return rows, truncated

        with monkeypatch.context() as combined:
            combined.setattr(legacy_owned, "evidence", forbidden)
            combined.setattr(target_collector, "bounded_rows", counted_rows)
            checked = explore_report(db, root, "learner", fork=True)
        assert sorted(item["ply"] for item in checked["branch"]["games"]) == [4, 4, 8]
        result = checked["branch_targets"]
        assert [pair for pair, _count in scanned].count(("fork", "execute")) == 1
        assert sum(count for _pair, count in scanned) == result["owned"]["examined"] <= 300
        target = next(
            item
            for item in result["owned"]["targets"]
            if (item["skill"], item["operation"], item["origin"])
            == ("relative_pin", "prevent", "existing")
        )
        assert target["miss_games"] == 2 and target["status"] == "reviewed"
        occurrences = {item["game_id"]: item for item in result["scope_binding"]["occurrences"]}
        observations = target["observations"]
        assert len({item["game_id"] for item in observations if item["outcome"] == "failure"}) == 2
        assert all(item["ply"] > occurrences[item["game_id"]]["ply"] for item in observations)
        assert target["public"]["status"] in {"matched", "provisional_match"}
        from chess_coach.opening_revision_material import worked as worked_material

        pin_hit = next(
            hit for hit in target["public"]["families"] if hit["family"] == "pin_prevention"
        )
        raw_pin, _ = checked["_target_session"].read("pin_prevention", pin_hit["window"])
        assert raw_pin is not None and "reference" not in raw_pin
        checked_pin = worked_material(checked["_target_session"], target, pin_hit, "played")
        assert checked_pin and checked_pin["kind"] == "pin_prevention" and checked_pin["reply"]

        import chess_coach.opening_revision_inputs as revision_inputs

        def unavailable_engine(*_args, **_kwargs):
            raise RuntimeError("deep engine is unavailable")

        with monkeypatch.context() as unavailable:
            unavailable.setattr(revision_inputs, "statuses", unavailable_engine)
            missing = explore_report(db, root, "learner", fork=True, revision=True)[
                "revision_judgments"
            ]
        assert missing["status"] == "withheld" and missing["reason"] == "source_or_deadline"
        assert any(item["material"] for item in missing["reference_targets"])

        def unrelated_failure(*_args, **_kwargs):
            raise RuntimeError("unrelated synthetic failure")

        with monkeypatch.context() as unexpected:
            unexpected.setattr(revision_inputs, "statuses", unrelated_failure)
            with pytest.raises(RuntimeError, match="unrelated synthetic failure"):
                explore_report(db, root, "learner", fork=True, revision=True)

        revision = explore_report(db, root, "learner", fork=True, revision=True)[
            "revision_judgments"
        ]
        reference = next(
            item
            for item in revision["reference_targets"]
            if item["skill"] == "relative_pin" and item["material"]
        )
        assert reference["operation"] == "prevent" and reference["origin"] == "existing"
        assert reference["material"]["move"] and reference["material"]["reply"]
        assert reference["material"]["targets"] and reference["material"]["consequence"]
        assert {item["ply"] for item in result["scope_binding"]["occurrences"]} == {4, 8}
        assert result["source"]["ply"] == next(
            item["ply"]
            for item in result["scope_binding"]["occurrences"]
            if item["position_id"] == result["source"]["position_id"]
        )
        from collections import Counter

        from chess_coach.opening_branch_scope import exact
        from chess_coach.opening_branch_target_binding import identity as branch_identity
        from chess_coach.opening_branch_target_evidence import item as target_item
        from chess_coach.opening_branch_target_rows import rows as target_rows
        from chess_coach.opening_integrated_public_session import Session
        from chess_coach.opening_queue_budget import BrowserBudget
        from chess_coach.tactical_course_budget import PreviewUnavailable

        rows, _truncated = target_rows(
            db, "learner", ("relative_pin", "prevent"), [item[0] for item in games], 299
        )
        same_ply = next(row for row in rows if row["id"] == evidence_ids[0])
        selected_at_fact = {same_ply["game_id"]: {"ply": same_ply["ply"]}}
        assert target_item(
            db, "learner", same_ply, selected_at_fact, {}, {}, Counter(), BrowserBudget(db)
        ) == (None, None, None)

        assert target_collector.MAX_EXAMINED == 300
        with monkeypatch.context() as limited:
            limited.setattr(target_collector, "MAX_EXAMINED", 2)
            bounded = explore_report(db, root, "learner", fork=True)["branch_targets"]["owned"]
            assert bounded["examined"] == 2
            assert bounded["incomplete"] and bounded["unvisited"]
            assert not any(item["status"] == "reviewed" for item in bounded["targets"])

        request_budget = BrowserBudget(db)
        scope = exact(db, "learner", checked["branch"], request_budget)
        other = next(item for item in games[:2] if item[1] != scope.exemplar_position)
        other_session = Session(
            db, root, "learner", other[0], other[1], "b8c6", request_budget.expires
        )
        with pytest.raises(ValueError, match="public and owned branch differ"):
            branch_identity(scope, other_session, "played")

        def expire_after_render(report):
            report["_budget"].expires = 0
            return "rendered"

        with pytest.raises(PreviewUnavailable, match="deadline"):
            explore_report(db, root, "learner", fork=True, render=expire_after_render)

        review_evidence(db, evidence_ids[0], decision="revoke", actor="fixture")
        revoked = explore_report(db, root, "learner", fork=True)["branch_targets"]
        assert not any(
            item["skill"] == "relative_pin"
            and item["public"]["status"] in {"matched", "provisional_match"}
            for item in revoked["owned"]["targets"]
        )
        assert revoked["owned"]["excluded"]["review rejected or revoked"] >= 1
        review_evidence(db, evidence_ids[0], decision="accept", actor="fixture")
        line = db.connection.execute(
            "SELECT id,score_value FROM decision_analysis_lines WHERE position_id=? AND role='played'",
            (pin_positions[0],),
        ).fetchone()
        assert line is not None and line["score_value"] is not None
        db.connection.execute(
            "UPDATE decision_analysis_lines SET score_value=? WHERE id=?",
            (line["score_value"] + 1, line["id"]),
        )
        db.connection.commit()
        stale = explore_report(db, root, "learner", fork=True)["branch_targets"]
        assert stale["owned"]["incomplete"] and stale["owned"]["unknown"]["stale"] >= 1
        db.connection.execute(
            "UPDATE decision_analysis_lines SET score_value=? WHERE id=?",
            (line["score_value"], line["id"]),
        )
        db.connection.commit()
        from chess_coach.opening_queue_files import MAX_BYTES

        oversized = db.connection.execute(
            "SELECT id,pv FROM decision_analysis_lines WHERE position_id=? AND role='played'",
            (pin_positions[0],),
        ).fetchone()
        assert oversized is not None
        db.connection.execute(
            "UPDATE decision_analysis_lines SET pv=? WHERE id=?",
            ("x" * (MAX_BYTES + 1), oversized["id"]),
        )
        db.connection.commit()
        refused = explore_report(db, root, "learner", fork=True)["branch_targets"]["owned"]
        assert refused["incomplete"]
        assert refused["unknown"]["analysis marker exceeds bounds or is unavailable"] >= 1
        db.connection.execute(
            "UPDATE decision_analysis_lines SET pv=? WHERE id=?", (oversized["pv"], oversized["id"])
        )
        db.connection.commit()
        run = db.connection.execute(
            "SELECT d.id,d.input_hash,d.output_hash FROM evidence_fact_links l "
            "JOIN detector_facts f ON f.id=l.fact_id JOIN detector_runs d ON d.id=f.run_id "
            "WHERE l.evidence_id=?",
            (evidence_ids[0],),
        ).fetchone()
        assert run is not None
        for field in ("input_hash", "output_hash"):
            db.connection.execute(
                f"UPDATE detector_runs SET {field}=? WHERE id=?",
                ("x" * (MAX_BYTES + 1), run["id"]),
            )
            db.connection.commit()
            refused = explore_report(db, root, "learner", fork=True)["branch_targets"]["owned"]
            assert refused["incomplete"]
            assert refused["unknown"]["linked fact unavailable or exceeds bounds"] >= 1
            db.connection.execute(
                f"UPDATE detector_runs SET {field}=? WHERE id=?", (run[field], run["id"])
            )
            db.connection.commit()
        assert len({item["game_key"] for item in result["scope_binding"]["occurrences"]}) == 3
        from chess_coach.opening_branch_early_scope import early
        from chess_coach.opening_storage import position_key

        board = chess.Board()
        board.push_uci("d2d4")
        early_candidates = [
            {
                "game_id": game_id,
                "position_id": db.connection.execute(
                    "SELECT id FROM positions WHERE game_id=? AND ply=2", (game_id,)
                ).fetchone()[0],
            }
            for game_id, _position_id, _ply in (games[0], games[2])
        ]
        early_scope = early(
            db,
            "learner",
            "black",
            position_key(board),
            ("d2d4",),
            early_candidates,
            BrowserBudget(db),
        )
        assert early_scope.kind == "early_parent_context" and len(early_scope.occurrences) == 2
        from chess_coach.opening_branch_targets import snapshot as target_snapshot
        from chess_coach.opening_explore import TOTAL_SECONDS
        from chess_coach.opening_explore_request import budget as explore_budget

        early_budget = explore_budget(db, None, None, TOTAL_SECONDS)
        early_session = Session(
            db,
            root,
            "learner",
            games[0][0],
            early_candidates[0]["position_id"],
            "g8f6",
            early_budget.expires,
        )
        early_result, early_confirm = target_snapshot(
            db, "learner", early_scope, early_session, early_budget, branch="candidate"
        )
        early_confirm()
        assert early_result["scope"] == "early_parent_context"
        assert (
            early_result["branch"] is None
            and early_result["source"]["demand_branch"] == "candidate"
        )
        assert early_result["source"]["ply"] == 2
        assert all(item["move"] == "d7d5" for item in early_result["scope_binding"]["occurrences"])
        with pytest.raises(ValueError, match="cohort incomplete"):
            early(
                db,
                "learner",
                "black",
                position_key(board),
                ("d2d4",),
                early_candidates[:1],
                BrowserBudget(db),
            )
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        patch.setattr(
            sys,
            "argv",
            [
                "chess-coach",
                "--db",
                str(db_path),
                "repertoire",
                "--learner",
                "learner",
                "--project-root",
                str(root),
                "--fork-nominations",
            ],
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.main()
        cli_result = json.loads(output.getvalue())["branch_targets"]
        cli_target = next(
            item
            for item in cli_result["owned"]["targets"]
            if (item["skill"], item["operation"], item["origin"])
            == ("relative_pin", "prevent", "existing")
        )
        assert cli_target["status"] == target["status"]
        assert {item["id"] for item in cli_target["observations"]} == {
            item["id"] for item in target["observations"]
        }
        assert cli_result["source"]["position_id"] == result["source"]["position_id"]
        assert cli_result["source"]["ply"] == result["source"]["ply"]
        assert cli_target["public"]["status"] == target["public"]["status"]
        patch.setattr(sys, "argv", [*sys.argv[:-1], "--revision-judgments"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.main()
        judgment = json.loads(output.getvalue())["judgments"]
        pin_reference = next(item for item in judgment["reference_targets"] if item["material"])
        assert pin_reference["material"] == reference["material"]
        assert pin_reference["skill"] == "relative_pin" and pin_reference["operation"] == "prevent"
        assert judgment["reference_role"] == "not_an_alternative_experiment"
        assert "reference" in judgment["rationale"]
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
        route = "/repertoire/explore?fork_nomination=1"
        assert client.get(route, base_url="https://coach.invalid").status_code == 403
        page = client.get(
            route, base_url="https://coach.invalid", headers={"Tailscale-User-Login": "fixture"}
        )
        assert page.status_code == 200 and b"Owned targets and public opportunities" in page.data
        assert b"relative pin / prevent / existing: reviewed" in page.data
        assert b"2 independent games with misses" in page.data
        assert b"Public worked example" in page.data
        assert "no-store" in page.headers["Cache-Control"]
        revision_page = client.get(
            "/repertoire/explore?fork_nomination=revision",
            base_url="https://coach.invalid",
            headers={"Tailscale-User-Login": "fixture"},
        )
        assert revision_page.status_code == 200
        assert b"Known reference-branch opportunities" in revision_page.data
        assert pin_reference["material"]["move"].encode() in revision_page.data
        assert pin_reference["material"]["reply"].encode() in revision_page.data
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before
