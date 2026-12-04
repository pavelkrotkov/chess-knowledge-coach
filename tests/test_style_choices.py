"""Selected-choice coverage, context confounding and private source links."""

import io
import json
import sys

import chess
import chess.engine
import chess.pgn

from chess_coach.cli import main
from chess_coach.db import Database
from chess_coach.deep_execution_worker import run_deep
from chess_coach.ingest import ingest_pgn
from chess_coach.style_report import style_report
from chess_coach.web import create_app
from tests.test_deep_execution import DeepEngine, options, prepare_selected, use_engine
from tests.test_deep_selection import LEARNER, OPPONENT, PGN


def line(pv, score=0, *, kind="cp", depth=5):
    return {
        "root_move": pv.split()[0],
        "pv": pv,
        "score_kind": kind,
        "score_value": score,
        "score_bound": "exact",
        "depth": depth,
        "status": "limited",
    }


def deep(*lines, status="complete"):
    return {"status": status, "result": {"alternatives": [{"line": item} for item in lines]}}


class FourPlyEngine(DeepEngine):
    def analyse(self, board, limit, multipv, root_moves=None):
        game = chess.pgn.read_game(io.StringIO(PGN))
        assert game is not None
        played = list(game.mainline_moves())[len(board.move_stack)]
        roots = root_moves or [
            played,
            *[m for m in board.legal_moves if m != played][: multipv - 1],
        ]
        values = []
        for move in roots:
            position = board.copy()
            pv = [move]
            position.push(move)
            for _ in range(3):
                next_move = next(iter(position.legal_moves))
                pv.append(next_move)
                position.push(next_move)
            values.append(
                {
                    "score": chess.engine.PovScore(chess.engine.Cp(0), board.turn),
                    "pv": pv,
                    "nodes": 200,
                    "depth": 5,
                    "time": 0.05,
                }
            )
        return values


def _check_retained_purpose_iterations():
    import asyncio
    import gc
    import threading
    import time
    import warnings
    from types import SimpleNamespace

    from chess_coach.purpose_final import final

    board = chess.Board()
    position = {"id": 1, "uci": "e2e4"}
    first = "e2e4 e7e5 g1f3 b8c6"
    second = "d2d4 d7d5 c1f4 g8f6"

    def info(rank, depth, pv, score=0, nodes=100):
        return {
            "multipv": rank,
            "depth": depth,
            "pv": [chess.Move.from_uci(move) for move in pv.split()],
            "score": chess.engine.PovScore(chess.engine.Cp(score), chess.WHITE),
            "nodes": nodes,
            "time": nodes / 100000,
        }

    class Stream:
        def __init__(self, events):
            self.events = iter(events)
            self.stopped = threading.Event()

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.stopped.set()

        def __aiter__(self):
            return self

        async def __anext__(self):
            event = next(self.events, None)
            if event is None:
                raise StopAsyncIteration
            if event == "stall":
                await asyncio.sleep(10)
            if event == "failure":
                raise RuntimeError("synthetic engine failure")
            return event

    class Protocol:
        def __init__(self, loop):
            self.loop, self.events, self.stream = loop, [], None
            self.expected = ["e2e4", "d2d4"]

        async def analysis(self, _board, _limit, *, multipv, root_moves):
            assert multipv == 2 and [move.uci() for move in root_moves] == self.expected
            self.stream = Stream(self.events)
            return self.stream

    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    protocol = Protocol(loop)
    engine = SimpleNamespace(protocol=protocol, timeout=0.2)
    try:
        protocol.events = [
            info(1, 4, first),
            info(2, 4, second),
            info(1, 5, second),
            info(2, 5, first),
            info(1, 6, first),
            info(2, 6, "d2d4 d7d5"),
            {"depth": 7, "nodes": 900, "time": 0.09},
        ]
        result, issue = final(engine, board, position, "d2d4", time.monotonic() + 2)
        assert issue is None and result["retained_depth"] == 5
        assert [item["line"]["root_move"] for item in result["lines"]] == ["d2d4", "e2e4"]
        assert result["work"]["nodes"] == 900 and result["work"]["depth"] == 7

        protocol.events = [
            info(1, 4, first),
            info(2, 4, second),
            info(1, 6, first),
            info(2, 6, second, score=200),
        ]
        result, issue = final(engine, board, position, "d2d4", time.monotonic() + 2)
        assert result["retained_depth"] == 6 and issue == "no_similar_alternative"

        bounded = info(1, 4, first)
        bounded["upperbound"] = True
        protocol.events = [bounded, info(2, 4, second)]
        assert (
            final(engine, board, position, "d2d4", time.monotonic() + 2)[1]
            == "no_complete_iteration"
        )
        protocol.events = [info(1, 4, first)]
        assert (
            final(engine, board, position, "d2d4", time.monotonic() + 2)[1]
            == "no_complete_iteration"
        )
        protocol.events = [info(2, 4, second)]
        assert (
            final(engine, board, position, "d2d4", time.monotonic() + 2)[1]
            == "no_complete_iteration"
        )

        protocol.events = [info(1, 4, first), info(1, 4, second), info(2, 4, second)]
        assert (
            final(engine, board, position, "d2d4", time.monotonic() + 2)[1]
            == "no_complete_iteration"
        )

        from chess_coach.opening_experiment import assess as assess_opening
        from chess_coach.opening_measure_search import search as opening_search

        def opening(events, root=board, decision=position):
            protocol.events = events
            return opening_search(engine, root, decision, "d2d4", time.monotonic() + 2)

        protocol.expected = ["e2e4", "d2d4"]
        protocol.events = [
            info(1, 4, first),
            info(2, 4, second),
            info(1, 6, first),
            info(2, 6, "d2d4 d7d5"),
            {"nodes": 190000, "depth": 7, "time": 0.9},
        ]
        measured = opening_search(engine, board, position, "d2d4", time.monotonic() + 2)
        assert measured["status"] == "complete" and measured["retained_depth"] == 4
        assert measured["work"]["nodes"] == 190000 and measured["work"]["depth"] == 7

        exact_three = [info(1, 4, "e2e4 e7e5 g1f3"), info(2, 4, "d2d4 d7d5 c1f4")]
        oversized = info(1, 7, "e2e4 " + "a2a3 " * 100)
        measured = opening([*exact_three, oversized, info(2, 7, second)])
        decision = {"fen": board.fen(), "played_uci": "e2e4"}
        assert measured["retained_depth"] == 4
        assert assess_opening(decision, {"uci": "d2d4"}, measured)[0] is not None

        short = [info(1, 5, "e2e4 e7e5"), info(2, 5, "d2d4 d7d5")]
        measured = opening(short)
        assert measured["status"] == "complete" and measured["retained_depth"] == 5
        assert assess_opening(decision, {"uci": "d2d4"}, measured)[1] == "short_line"

        gap = [
            info(1, 4, first),
            info(2, 4, second),
            info(1, 6, first),
            info(2, 6, second, score=-120),
        ]
        measured = opening(gap)
        assert measured["retained_depth"] == 6
        assert assess_opening(decision, {"uci": "d2d4"}, measured)[1] == "score_gap"
        assert opening([*gap, {"nodes": 200001}])["reason"] == "node_limit_unverified"

        history = chess.Board()
        history.push_uci("g1f3")
        history.push_uci("g8f6")
        protocol.expected = ["f3g1", "d2d4"]
        history_position = {"id": 1, "uci": "f3g1"}
        history_events = [
            info(1, 4, "f3g1 b8c6 b1c3"),
            info(2, 4, "d2d4 d7d5 c1f4"),
            info(1, 6, "f3g1 f6g8 b1c3"),
            info(2, 6, "d2d4 d7d5 c1f4"),
        ]
        assert (
            opening(history_events, history, history_position)["reason"]
            == "incomparable_depth_or_history"
        )
        protocol.expected = ["e2e4", "d2d4"]

        protocol.events = [info(1, 4, first), info(2, 4, second), "failure"]
        assert final(engine, board, position, "d2d4", time.monotonic() + 2)[1] == "engine_failure"

        protocol.events = ["stall"]
        result, issue = final(engine, board, position, "d2d4", time.monotonic() + 0.2)
        assert issue == "worker_deadline"
        assert result["work"] == {
            "nodes": None,
            "depth": None,
            "time_seconds": None,
            "shared_search": True,
            "requested_nodes": 200000,
            "node_limit_exceeded": False,
        }
        assert protocol.stream is not None
        assert protocol.stream.stopped.wait(1)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=2)
        loop.close()

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        engine.protocol = Protocol(loop)
        assert final(engine, board, position, "d2d4", time.monotonic() + 2)[1] == "engine_failure"
        gc.collect()
    assert not any("was never awaited" in str(warning.message) for warning in caught)


def test_profile_uses_owned_current_deep_results_and_private_browser(tmp_path, monkeypatch, capsys):
    _check_retained_purpose_iterations()
    path = tmp_path / "style.sqlite"
    db, selection_id = prepare_selected(path, monkeypatch, per_game=6)
    use_engine(monkeypatch, FourPlyEngine(db))
    run_deep(db, selection_id, learner=LEARNER, options=options(max_jobs=6))
    report = style_report(db, LEARNER)
    assert report["coverage"]["decisions"] == 6
    assert report["selection_counts"]["selected"] == 6
    assert report["selection_counts"]["selection_eligible"] == 6
    assert report["selection_counts"]["selection_capped_out"] == 0
    assert report["selection_counts"]["comparable"] > 0
    item = report["observations"][0]
    assert item["selection_id"] == selection_id and item["analysis_run_id"]
    assert item["played_line"]["root_move"] == item["played_move"]
    assert item["context"]["familiarity"] == "unknown"
    # Control candidates have their own coverage and preserve check-response counts.
    from collections import defaultdict

    from chess_coach import style_center_control, style_purpose_evaluate, style_purpose_view
    from chess_coach.style_counts import counts

    board = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    played = line("e4d5 e8d7 e1d2 d7d6")
    other = line("e1d2 e8d7 d2e3 d7d6")
    view = {
        "attempts": [
            {
                "number": 1,
                "final": {
                    "lines": [
                        {"rank": 1, **played},
                        {"rank": 2, **other},
                    ]
                },
            }
        ],
        "limits": {},
    }
    context = {
        "game_id": item["game_id"],
        "position_id": item["position_id"],
        "ply": item["ply"],
        "played_move": "e4d5",
        "pre_move_fen": board.fen(),
        "game_outcome": "unknown",
    }
    slot = {
        "kind": "control",
        "game_id": context["game_id"],
        "position_id": context["position_id"],
        "request_id": 1,
        "sequence": 1,
    }
    snapshot = {"board": board, "position": {"uci": "e4d5"}}

    def state():
        return {
            "views": {},
            "counts": defaultdict(int),
            "observations": [],
            "center_control": {"coverage": defaultdict(int), "seen": set(), "observations": []},
            "early_center": {"coverage": defaultdict(int), "seen": set(), "observations": []},
        }

    original_view = style_purpose_evaluate.current_view
    with monkeypatch.context() as patch:
        patch.setattr(style_purpose_evaluate, "current_view", lambda *args: ("current", view))
        patch.setattr(style_center_control, "current_opening", lambda *args: None)
        patch.setattr(style_center_control, "describe_context", lambda *args: item["context"])
        current = state()
        style_purpose_evaluate.evaluate(db, LEARNER, slot, context, snapshot, current, set())
        style_purpose_evaluate.evaluate(db, LEARNER, slot, context, snapshot, current, set())
        assert current["counts"]["control_outside_check"] == 2
        assert current["center_control"]["coverage"]["duplicate"] == 1
        center_items = current["center_control"]["observations"]
        assert len(center_items) == 1 and not current["observations"]
        targeted_slot = {**slot, "early_center_target": True}
        targeted = state()
        style_purpose_evaluate.evaluate(
            db, LEARNER, targeted_slot, context, snapshot, targeted, set()
        )
        style_purpose_evaluate.evaluate(
            db, LEARNER, targeted_slot, context, snapshot, targeted, set()
        )
        assert targeted["early_center"]["coverage"]["duplicate"] == 1
        assert targeted["early_center"]["observations"][0]["choice"] == "played_capture"
        assert not targeted["center_control"]["observations"]
        assert center_items[0]["choices"] == {"center_file_opening": "file_opened"}
        dimension = counts(center_items, "center_file_opening")
        assert dimension["opportunities"] == dimension["games"] == 1
        assert not dimension["sufficient"]
        overlap = state()
        style_purpose_evaluate.evaluate(
            db,
            LEARNER,
            slot,
            context,
            snapshot,
            overlap,
            {(slot["game_id"], slot["position_id"])},
        )
        assert overlap["counts"]["control_duplicate"] == 1
        assert overlap["center_control"]["coverage"]["overlap"] == 1
        targeted_overlap = state()
        style_purpose_evaluate.evaluate(
            db,
            LEARNER,
            targeted_slot,
            context,
            snapshot,
            targeted_overlap,
            {(slot["game_id"], slot["position_id"])},
        )
        assert targeted_overlap["early_center"]["coverage"]["ordinary_overlap"] == 1
        assert not overlap["center_control"]["observations"]
        mismatch = state()
        bad_snapshot = {"board": board, "position": {"uci": "e1d2"}}
        style_purpose_evaluate.evaluate(db, LEARNER, slot, context, bad_snapshot, mismatch, set())
        assert mismatch["counts"]["control_history_unavailable"] == 1
        assert not mismatch["center_control"]["observations"]
        patch.setattr(style_purpose_evaluate, "current_view", lambda *args: ("stale", None))
        stale = state()
        style_purpose_evaluate.evaluate(db, LEARNER, slot, context, snapshot, stale, set())
        assert stale["counts"]["control_stale"] == 1
        targeted_stale = state()
        style_purpose_evaluate.evaluate(
            db, LEARNER, targeted_slot, context, snapshot, targeted_stale, set()
        )
        assert targeted_stale["early_center"]["coverage"]["stale"] == 1
        assert not stale["center_control"]["observations"]
        patch.setattr(style_purpose_evaluate, "current_view", original_view)
        patch.setattr(style_purpose_view, "slot_matches_request", lambda *args: False)
        changed = state()
        style_purpose_evaluate.evaluate(db, LEARNER, slot, context, snapshot, changed, set())
        assert changed["counts"]["control_source_unknown"] == 1
        assert not changed["center_control"]["observations"]
        changed_target = state()
        style_purpose_evaluate.evaluate(
            db, LEARNER, targeted_slot, context, snapshot, changed_target, set()
        )
        assert changed_target["early_center"]["coverage"]["unchecked"] == 1
        patch.setattr(style_purpose_evaluate, "current_view", lambda *args: ("current", view))
        view["attempts"][0]["final"]["lines"][1]["depth"] = 3
        shallow = state()
        style_purpose_evaluate.evaluate(db, LEARNER, slot, context, snapshot, shallow, set())
        assert shallow["center_control"]["coverage"]["unavailable"] == 1
        style_purpose_evaluate.evaluate(
            db, LEARNER, targeted_slot, context, snapshot, shallow, set()
        )
        assert shallow["early_center"]["coverage"]["unsupported"] == 1
        assert not shallow["center_control"]["observations"]

    from chess_coach.style_early_center_report import summary as early_summary

    report["early_center"] = early_summary(targeted["early_center"])
    report["center_control"] = {
        **dimension,
        "observations": center_items,
        "coverage": dict(current["center_control"]["coverage"]),
        "scope": "Bounded control candidates.",
    }
    db.close()
    monkeypatch.setattr(
        sys, "argv", ["chess-coach", "--db", str(path), "style-choices", "--learner", LEARNER]
    )
    main()
    output = capsys.readouterr().out
    cli_report = json.loads(output)
    assert cli_report["version"] == "style-choices-v14"
    assert "center_control" in cli_report
    assert "not prior exposure" in cli_report["familiarity_note"]
    assert "overlapping games" in cli_report["trend_note"]
    assert LEARNER not in output and OPPONENT not in output
    assert "game_key" not in output and "fingerprint" not in output
    app = create_app(
        db_path=path,
        subject=LEARNER,
        actor="reviewer",
        corpus="test",
        login="login",
        origin="https://coach.invalid",
    )
    client = app.test_client()
    assert client.get("/style-choices", base_url="https://coach.invalid").status_code == 403
    page = client.get(
        "/style-choices",
        base_url="https://coach.invalid",
        headers={"Tailscale-User-Login": "login"},
    )
    assert page.status_code == 200 and b"Source choices" in page.data
    assert f"/decisions/{item['position_id']}".encode() in page.data
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.web_style.style_report", lambda *args, **kwargs: report)
        page = client.get(
            "/style-choices",
            base_url="https://coach.invalid",
            headers={"Tailscale-User-Login": "login"},
        )
        assert b"Center-file choices from control comparisons" in page.data
        assert b"Early central pawn choices" in page.data
        assert b"These lines show conditional continuations." in page.data
        assert b"Insufficient data for a direction" in page.data
        assert b"control diagnostic" in page.data
    _prepared_style_projection_workflow(path, tmp_path, monkeypatch, capsys)


def test_duplicate_imports_do_not_count_as_independent_games(monkeypatch, tmp_path):
    from chess_coach import style_schedule_candidates, style_schedule_control
    from chess_coach.style_early_center_compare import observation as early_observation
    from chess_coach.style_schedule_candidate import candidate

    root = chess.Board()
    root.push_uci("e2e4")
    root.push_uci("d7d5")
    capture = {"uci": "e4d5", "ply": 3, "game_id": 1, "id": 3}
    quiet = {**capture, "uci": "g1f3"}
    assert candidate(capture, root)["early_center"] and candidate(quiet, root)["early_center"]
    assert not candidate({**capture, "ply": 21}, root)["early_center"]

    # The scheduled scout searches only the opposite legal category.
    import time

    from chess_coach import purpose_search
    from chess_coach.purpose_config import EARLY_CENTER
    from chess_coach.purpose_lines import native
    from chess_coach.purpose_view_binding import matches as matches_purpose

    class ScoutEngine:
        def __init__(self):
            self.calls = []

        def analyse(self, board, limit, multipv, root_moves=None):
            self.calls.append((multipv, root_moves))
            assert root_moves and multipv == min(2, len(root_moves))
            return [
                {
                    "pv": [move],
                    "score": chess.engine.PovScore(chess.engine.Cp(0), board.turn),
                    "depth": 5,
                    "nodes": 100,
                }
                for move in root_moves[:multipv]
            ]

    final_calls = []

    def final(engine, board, position, nominee, deadline):
        final_calls.append((position["uci"], nominee))
        moves = [board.parse_uci(position["uci"]), board.parse_uci(nominee)]
        lines, invalid = native(
            position,
            board,
            [
                {
                    "pv": [move],
                    "score": chess.engine.PovScore(chess.engine.Cp(0), board.turn),
                    "depth": 5,
                    "nodes": 100,
                }
                for move in moves
            ],
        )
        assert not invalid
        return {"lines": lines, "roots": [move.uci() for move in moves]}, None

    with monkeypatch.context() as patch:
        patch.setattr(purpose_search, "final", final)
        for position in (capture, quiet):
            engine = ScoutEngine()
            result, issue = purpose_search.search(
                engine, root, position, time.monotonic() + 10, policy=EARLY_CENTER
            )
            assert issue is None and len(engine.calls) == 1
            assert matches_purpose(
                result, position["uci"], board=root, position=position, policy=EARLY_CENTER
            )
            offered = [move.uci() for move in engine.calls[0][1]]
            if position is quiet:
                assert engine.calls[0][0] == 1 and offered == ["e4d5"]
            else:
                assert "e4d5" not in offered and "g1f3" in offered
                assert matches_purpose(result, position["uci"])
            result["scout"]["lines"][0]["line"]["root_move"] = position["uci"]
            assert not matches_purpose(
                result, position["uci"], board=root, position=position, policy=EARLY_CENTER
            )

        class PartialScout(ScoutEngine):
            def __init__(self, missing):
                super().__init__()
                self.missing = missing

            def analyse(self, *args, **kwargs):
                lines = super().analyse(*args, **kwargs)
                lines[0].pop(self.missing)
                return lines

        for missing in ("pv", "score", "depth"):
            partial, issue = purpose_search.search(
                PartialScout(missing), root, capture, time.monotonic() + 10, policy=EARLY_CENTER
            )
            assert issue is None and partial["scout"]["lines"][0]["rank"] == 2
            assert matches_purpose(
                partial, capture["uci"], board=root, position=capture, policy=EARLY_CENTER
            )
            from copy import deepcopy

            for field, value in (
                ("decision_fen", chess.Board().fen()),
                ("pv", partial["scout"]["lines"][0]["line"]["root_move"] + " a1a8"),
                ("score_value", None),
                ("depth", None),
            ):
                corrupt = deepcopy(partial)
                corrupt["scout"]["lines"][0]["line"][field] = value
                assert not matches_purpose(
                    corrupt, capture["uci"], board=root, position=capture, policy=EARLY_CENTER
                )

        class BoundedScout(ScoutEngine):
            def __init__(self, bound):
                super().__init__()
                self.bound = bound

            def analyse(self, *args, **kwargs):
                lines = super().analyse(*args, **kwargs)
                lines[0][self.bound + "bound"] = True
                return lines

        for bound in ("upper", "lower"):
            bounded, issue = purpose_search.search(
                BoundedScout(bound), root, quiet, time.monotonic() + 10, policy=EARLY_CENTER
            )
            assert issue is None and bounded["scout"]["lines"][0]["line"]["score_bound"] == bound
            assert matches_purpose(
                bounded, quiet["uci"], board=root, position=quiet, policy=EARLY_CENTER
            )
        patch.setattr(purpose_search, "final", lambda *_: ({}, "no_similar_alternative"))
        assert (
            purpose_search.search(
                ScoutEngine(), root, capture, time.monotonic() + 10, policy=EARLY_CENTER
            )[1]
            == "no_similar_alternative"
        )
    assert len(final_calls) == 7
    chosen = candidate(capture, root)
    fallback = {"game_id": 2, "position_id": 4, "early_center": False}
    with monkeypatch.context() as patch:
        patch.setattr(style_schedule_control, "choose", lambda *_: fallback)
        selected, targeted, count = style_schedule_control.control(
            None, "fixture", 1, [chosen, fallback]
        )
        assert selected == chosen and targeted and count == 1
        selected, targeted, _ = style_schedule_control.control(
            None, "fixture", 2, [chosen, fallback]
        )
        assert selected == fallback and not targeted

    # A terminal reserved request must not displace an independent fresh game.
    from collections import defaultdict

    from chess_coach.deep_selection_source import learner_key
    from chess_coach.style_early_center_report import slot_coverage

    fresh_db = Database(":memory:")
    fresh_db.initialize()
    ingest_pgn(fresh_db, PGN)
    ingest_pgn(fresh_db, PGN.replace(OPPONENT, "Independent opponent"))
    positions = [
        [
            row[0]
            for row in fresh_db.connection.execute(
                "SELECT id FROM positions WHERE game_id=? ORDER BY ply LIMIT 2", (game_id,)
            )
        ]
        for game_id in (1, 2)
    ]
    key = learner_key(LEARNER)
    for number, (game_id, position_id) in enumerate(
        ((1, positions[0][0]), (2, positions[1][1])), start=1
    ):
        fresh_db.connection.execute(
            """INSERT INTO purpose_analysis_requests
            (game_id,position_id,learner_key,purpose,policy_version,source_fingerprint,
             config_json,request_fingerprint,status)
            VALUES(?,?,?,'candidate-comparison','candidate-comparison-v1',?,'{}',?,'insufficient')""",
            (game_id, position_id, key, str(number), str(number)),
        )
    fresh_db.connection.execute(
        """INSERT INTO style_schedule_cycles(learner_key,sequence,coverage_json)
        VALUES(?,1,'{"early_center_policy":"early-center-v1","early_center_targeted":true}')""",
        (key,),
    )
    fresh_db.connection.execute(
        """INSERT INTO style_schedule_slots(cycle_id,kind,game_id,position_id,status,detail,request_id)
        VALUES(1,'control',1,?,'insufficient','insufficient',1)""",
        (positions[0][0],),
    )
    first = {**chosen, "game_id": 1, "position_id": positions[0][0], "_game_key": "a"}
    second = {**chosen, "game_id": 2, "position_id": positions[1][0], "_game_key": "b"}
    # Ambiguous evidence must not consume the single protection nomination;
    # a success/failure row is only a nomination, not proof of a current source.
    from chess_coach.learner_identity import normalize_identity
    from chess_coach.material_policy import MAPPER
    from chess_coach.style_protection_schedule_budget import resolution_budget
    from chess_coach.style_protection_schedule_discover import discover
    from chess_coach.style_schedule_budget import history_budget

    subject = normalize_identity(LEARNER)
    for position_id, outcome in (
        (first["position_id"], "ambiguous"),
        (second["position_id"], "failure"),
    ):
        run = fresh_db.connection.execute(
            """INSERT INTO mapping_runs
            (producer,position_id,subject,operation,scope_key,mapper_version,input_json,
             input_hash,output_hash,created_at,status)
            VALUES(?,?,?,'prevent','fixture','1','{}',?,'fixture','2026-01-01','active')""",
            (MAPPER, position_id, subject, str(position_id)),
        )
        fresh_db.connection.execute(
            """INSERT INTO evidence_mappings
            (position_id,skill,operation,outcome,confidence,subject,mapping_run_id)
            VALUES(?,'hanging_piece','prevent',?,1,?,?)""",
            (position_id, outcome, subject, run.lastrowid),
        )
    fresh_db.connection.commit()
    with monkeypatch.context() as patch, resolution_budget() as proofs, history_budget() as work:
        patch.setattr(
            "chess_coach.style_protection_schedule_rotation.rank",
            lambda _key, _kind, game, position: (game, position),
        )
        assert discover(fresh_db, LEARNER, key, [first], [], work) == (
            None,
            None,
            "no_evidence_candidate",
            0,
        )
        selected_protection, binding, reason, _ = discover(
            fresh_db, LEARNER, key, [first, second], [], work
        )
        assert (selected_protection, binding, reason) == (
            second,
            None,
            "source_or_proof_unavailable",
        )
        assert proofs["used"] == 1
    identities = {1: "a", 2: "b"}
    selected, targeted, nominated = style_schedule_control.select(
        fresh_db, key, 5, [first, second], None, identities=identities
    )
    assert selected == second and targeted and nominated == 2
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.style_schedule_fresh_history.reached", lambda: True)
        _selected, deadline_targeted, _nominated = style_schedule_control.select(
            fresh_db, key, 5, [first, second], None, identities=identities
        )
        assert not deadline_targeted
    # Request creation still checks the exact owned source and records only pending work.
    from chess_coach.purpose_request import create as create_purpose

    fresh_db.connection.commit()
    with monkeypatch.context() as patch:
        patch.setattr(
            "chess_coach.purpose_request.configuration",
            lambda *_args: (None, {"fixture": "no-engine"}),
        )
        request = create_purpose(fresh_db, second["position_id"], LEARNER)
    assert request["status"] == "pending"
    fresh_db.connection.execute(
        "UPDATE purpose_analysis_requests SET status='complete' WHERE id=?",
        (request["request_id"],),
    )
    selected, targeted, nominated = style_schedule_control.select(
        fresh_db, key, 5, [first, second], None, identities=identities
    )
    assert selected in (first, second) and not targeted and nominated == 2
    coverage = defaultdict(int)
    slot_coverage(
        {"early_center_cycle": True, "early_center_target": False, "early_center_no_fresh": True},
        {},
        coverage,
    )
    assert coverage["fallback"] == coverage["no_fresh"] == 1
    fresh_db.close()

    # An older ordinary job may finish after allocation but before the targeted slot.
    from chess_coach import style_schedule_standard_worker
    from chess_coach.pipeline_config import PipelineConfig
    from chess_coach.style_schedule_queue import pending as pending_style

    dispatch_db = Database(":memory:")
    dispatch_db.initialize()
    center_pgn = PGN.split("\n\n")[0] + "\n\n1. e4 d5 2. exd5 Qxd5 *"
    ingest_pgn(dispatch_db, center_pgn)
    position = dispatch_db.connection.execute(
        "SELECT id FROM positions WHERE game_id=1 AND ply=3"
    ).fetchone()[0]
    for sequence, coverage_json in (
        (0, "{}"),
        (1, '{"early_center_policy":"early-center-v1","early_center_targeted":true}'),
    ):
        cursor = dispatch_db.connection.execute(
            "INSERT INTO style_schedule_cycles(learner_key,sequence,coverage_json) VALUES(?,?,?)",
            (key, sequence, coverage_json),
        )
        dispatch_db.connection.execute(
            """INSERT INTO style_schedule_slots(cycle_id,kind,game_id,position_id,status,detail)
            VALUES(?,'control',1,?,'ready','eligible')""",
            (cursor.lastrowid, position),
        )
    dispatch_db.connection.commit()
    slots = pending_style(dispatch_db, LEARNER)
    assert (
        len(slots) == 2 and not slots[0]["early_center_target"] and slots[1]["early_center_target"]
    )
    from chess_coach.style_schedule_fresh import available as fresh_available

    identity = {1: "a"}
    assert not fresh_available(
        dispatch_db,
        key,
        [{**chosen, "game_id": 1, "position_id": position, "_game_key": "a"}],
        identity,
    )

    def finish_ordinary(db, request_id, *_args, **_kwargs):
        db.connection.execute(
            "UPDATE purpose_analysis_requests SET status='insufficient' WHERE id=?", (request_id,)
        )
        db.connection.commit()
        return {"status": "insufficient", "detail": "fixture"}

    with monkeypatch.context() as patch:

        def stub_configuration(*_args, **kwargs):
            return None, {
                "engine_path": "fixture",
                "fixture": "no-engine",
                "purpose_policy": kwargs.get("policy", "candidate-comparison-v1"),
            }

        patch.setattr("chess_coach.purpose_request.configuration", stub_configuration)
        patch.setattr("chess_coach.purpose_current.configuration", stub_configuration)
        patch.setattr(style_schedule_standard_worker, "run", finish_ordinary)
        config = PipelineConfig(learner=LEARNER)
        ordinary = style_schedule_standard_worker.process_standard(
            dispatch_db, config, slots[0], None
        )
        targeted = style_schedule_standard_worker.process_standard(
            dispatch_db, config, slots[1], None
        )
        reused = style_schedule_standard_worker.process_standard(
            dispatch_db, config, slots[1], None
        )
        from chess_coach.purpose_current import current, owned

        row = owned(dispatch_db, targeted["request_id"], LEARNER)
        _, stored_config = current(dispatch_db, row, LEARNER)
        assert stored_config["purpose_policy"] == EARLY_CENTER
        from chess_coach.purpose_view import show as show_purpose

        assert (
            "opposite central pawn-capture category"
            in show_purpose(dispatch_db, targeted["request_id"], LEARNER)["scope"]
        )
    assert ordinary["status"] == targeted["status"] == "insufficient"
    assert ordinary["request_id"] != targeted["request_id"]
    assert reused["detail"] == "terminal_request_reused" and reused["status"] == "unknown"
    row = dispatch_db.connection.execute(
        "SELECT request_id,status FROM style_schedule_slots WHERE id=?", (slots[1]["id"],)
    ).fetchone()
    assert row["request_id"] == targeted["request_id"] and row["status"] == "unknown"

    assert (
        dispatch_db.connection.execute(
            "SELECT policy_version FROM purpose_analysis_requests WHERE id=?",
            (targeted["request_id"],),
        ).fetchone()[0]
        == EARLY_CENTER
    )
    dispatch_db.close()

    played = line("e4d5 d8d5 b1c3 d5e5")
    alternative = line("g1f3 d5e4 f3g5 e4e3")
    context = {"game_id": 1, "position_id": 3, "ply": 3, "played_move": "e4d5"}
    slot = {"request_id": 1, "sequence": 1}
    view = {
        "attempts": [
            {
                "number": 1,
                "final": {
                    "lines": [
                        {"rank": 1, **played},
                        {"rank": 2, **alternative},
                    ]
                },
            }
        ]
    }
    status, item = early_observation(context, slot, {"board": root}, view)
    assert status == "admitted" and item["choice"] == "played_capture"
    context["played_move"] = "g1f3"
    status, item = early_observation(context, slot, {"board": root}, view)
    assert status == "admitted" and item["choice"] == "alternative_capture"
    view["attempts"][0]["final"]["lines"][0]["depth"] = 3
    assert early_observation(context, slot, {"board": root}, view)[0] == "unsupported"

    db = Database(":memory:")
    db.initialize()
    ingest_pgn(db, PGN)
    ingest_pgn(db, PGN.replace('Event "Synthetic"', 'Event "Second import"'))
    report = style_report(db, LEARNER)
    assert report["coverage"]["examined_games"] == 2
    assert report["coverage"]["independent_games"] == 1
    assert report["coverage"]["duplicate_games"] == 1
    assert report["coverage"]["familiarity_history_incomplete"]
    assert report["coverage"]["decisions"] == 6
    assert report["coverage"]["outcomes"] == {"unknown": 1}

    # A bounded schedule can prioritize a checked turn only after full replay.
    from chess_coach import style_schedule_nomination, style_schedule_nomination_game
    from chess_coach.deep_selection_source import learner_key
    from chess_coach.style_schedule_budget import history_budget
    from chess_coach.style_schedule_candidates import allocate
    from chess_coach.style_schedule_nomination import prioritize
    from chess_coach.style_schedule_scan import read_games

    db = Database(":memory:")
    db.initialize()
    ingest_pgn(db, PGN)
    checked = PGN[: PGN.index("1. e4")] + "1. d4 c6 2. e4 Qa5+ 3. Ke2 *\n"
    ingest_pgn(db, checked)
    games = [
        (db.connection.execute("SELECT * FROM games WHERE id=?", (i,)).fetchone(), color)
        for i, color in ((1, "white"), (2, "white"))
    ]
    with history_budget() as budget:
        budget["limit"] = 12
        ordered, coverage = prioritize(db, games, 0)
        assert ordered[0][0]["id"] == 2
        assert coverage["nomination_games"] == 1
        assert coverage["nomination_turns"] == 1
        assert coverage["structural_nomination_games"] == 1
        assert coverage["structural_nomination_turns"] == 1
        assert coverage["structural_nomination_prioritized"]
        candidates, _, _, exhausted, reconstructed = read_games(db, ordered, 0)
        assert reconstructed == 1 and exhausted
        assert any(item["in_check"] and item["status"] == "ready" for item in candidates)
        assert budget["used"] == 12
    with history_budget() as budget:
        budget["limit"] = 12
        coverage, slots, _ = allocate(db, LEARNER, learner_key(LEARNER), 0)
        assert coverage["nomination_games"] == 1
        assert coverage["reconstructed_games"] == 1 and coverage["history_budget_exhausted"]
        assert dict(slots)["target"]["game_id"] == 2
        assert coverage["structural_replayed_positions"] == 1
        assert coverage["structural_target_selected"]
    # A plausible FEN is not proof that the recorded move or game is valid.
    db.connection.execute("UPDATE positions SET uci='a1a1' WHERE game_id=2 AND ply=5")
    ordered, coverage = prioritize(db, games, 0)
    assert coverage["nomination_unknown_games"] == 1 and ordered[0][0]["id"] == 1
    with history_budget() as budget:
        budget["limit"] = 100
        candidates, skipped, _, _, reconstructed = read_games(db, ordered, 0)
        assert skipped == 1 and reconstructed == 1
        assert not any(item["in_check"] for item in candidates)
    db.connection.execute("UPDATE positions SET uci='e1e2' WHERE game_id=2 AND ply=5")
    after_fen = db.connection.execute(
        "SELECT fen FROM positions WHERE game_id=2 AND ply=5"
    ).fetchone()[0]
    db.connection.execute(
        "UPDATE positions SET fen=(SELECT fen FROM positions WHERE game_id=2 AND ply=4) "
        "WHERE game_id=2 AND ply=5"
    )
    ordered, coverage = prioritize(db, games, 0)
    assert coverage["nomination_unknown_games"] == 1 and ordered[0][0]["id"] == 1
    db.connection.execute("UPDATE positions SET fen=? WHERE game_id=2 AND ply=5", (after_fen,))
    db.connection.commit()
    forced = PGN.replace('White "fixture_learner"', 'White "fixture_opponent"')
    forced = forced.replace('Black "fixture_opponent"', 'Black "fixture_learner"')
    forced = forced[: forced.index("1. e4")] + "1. e4 f6 2. Qh5+ g6 *\n"
    ingest_pgn(db, forced)
    forced_game = db.connection.execute("SELECT * FROM games WHERE id=3").fetchone()
    ordered, coverage = prioritize(db, [(forced_game, "black"), games[1]], 0)
    assert ordered[0][0]["id"] == 2 and coverage["nomination_games"] == 1
    # Another legal nonforced check has only interpositions: it remains a
    # fallback, while a genuinely different legal response gets priority.
    same = PGN.replace('White "fixture_learner"', 'White "fixture_opponent"')
    same = same.replace('Black "fixture_opponent"', 'Black "fixture_learner"')
    same = same[: same.index("1. e4")] + "1. e4 d5 2. Bb5+ c6 *\n"
    ingest_pgn(db, same)
    same_game = db.connection.execute("SELECT * FROM games WHERE id=4").fetchone()
    ordered, coverage = prioritize(db, [(same_game, "black"), games[1]], 0)
    assert ordered[0][0]["id"] == 2 and coverage["nomination_games"] == 2
    assert coverage["structural_nomination_games"] == 1
    assert coverage["structural_nomination_turns"] == 1
    assert coverage["structural_nomination_prioritized"]
    from chess_coach.style_defense_nomination import distinct
    from chess_coach.style_schedule_game import game_candidates
    from chess_coach.style_schedule_target import target as choose_target

    different_board = chess.Board()
    for san in ("d4", "c6", "e4", "Qa5+"):
        different_board.push_san(san)
    assert distinct(different_board, different_board.parse_san("Ke2")) is True
    capture_board = chess.Board("rnbq1bnr/p2ppkpp/5p2/1pp5/2B1P3/5P1P/PPPP2PR/RNBQK1N1 b Q - 2 7")
    assert capture_board.is_valid() and capture_board.is_check()
    assert distinct(capture_board, capture_board.parse_uci("f7e8")) is True
    from chess_coach.style_defense_evasion import response as defense_response

    assert not defense_response(capture_board, "f7e8")["capture"]
    assert defense_response(capture_board, "b5c4")["capture"]
    same_board = chess.Board()
    for san in ("e4", "d5", "Bb5+"):
        same_board.push_san(san)
    assert distinct(same_board, same_board.parse_san("c6")) is False
    forced_board = chess.Board()
    for san in ("e4", "f6", "Qh5+"):
        forced_board.push_san(san)
    assert distinct(forced_board, forced_board.parse_san("g6")) is False
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.style_defense_nomination.lines_safe", lambda *_: False)
        assert distinct(different_board, different_board.parse_san("Ke2")) is None
        _, unknown_coverage = prioritize(db, games, 0)
        assert unknown_coverage["structural_nomination_unknown_turns"] == 1
        assert not unknown_coverage["structural_nomination_prioritized"]
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.style_defense_nomination.MAX_MOVES", 0)
        assert distinct(different_board, different_board.parse_san("Ke2")) is None
    # A qualifying alternate finishing after the worker deadline is not nominated.
    deadline = [False]

    def late_line(*_args):
        deadline[0] = True
        return True

    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.style_defense_nomination.reached", lambda: deadline[0])
        patch.setattr("chess_coach.style_defense_nomination.lines_safe", late_line)
        assert distinct(different_board, different_board.parse_san("Ke2")) is None
    replayed = game_candidates(db, same_game, "black") + game_candidates(db, games[1][0], "white")
    with monkeypatch.context() as patch:
        patch.setattr(
            "chess_coach.style_schedule_rotation.rank",
            lambda _key, _kind, game, position: (-game, position),
        )
        chosen, structural, unknown = choose_target(db, learner_key(LEARNER), 0, replayed)
        assert chosen["game_id"] == 2 and structural == 1 and unknown == 0
        fallback_target, _, _ = choose_target(db, learner_key(LEARNER), 1, replayed)
        assert fallback_target["game_id"] == 4
    # In one fully replayed game, choose the structurally distinct later root
    # instead of two earlier same-category check evasions on priority cycles.
    two_checks = PGN[: PGN.index("1. e4")] + (
        "1. Na3 c6 2. d4 Qa5+ 3. b4 Qxb4+ 4. Qd2 a5 5. Qxb4 a4 "
        "6. f3 Ra5 7. Qb6 Rh5 8. Qd8+ Kxd8 9. Kf2 d6 10. Bd2 e5 "
        "11. Kg3 Rh3+ 12. Kf2 *\n"
    )
    ingest_pgn(db, two_checks)
    combined_game = db.connection.execute("SELECT * FROM games WHERE id=5").fetchone()
    same_game_roots = game_candidates(db, combined_game, "white")
    checks = [item for item in same_game_roots if item["in_check"]]
    assert [item["structural_defense"] for item in checks] == [False, False, True]
    with monkeypatch.context() as patch:
        patch.setattr(
            "chess_coach.style_schedule_rotation.rank",
            lambda _key, _kind, game, position: (game, position),
        )
        priority_root, count, _ = choose_target(db, learner_key(LEARNER), 0, same_game_roots)
        fallback_root, _, _ = choose_target(db, learner_key(LEARNER), 1, same_game_roots)
    assert count == 1 and priority_root["position_id"] == checks[-1]["position_id"]
    assert fallback_root["position_id"] == checks[0]["position_id"]
    from chess_coach.style_schedule_priority import choose as structural_choice

    qualified = [
        item for item in replayed + same_game_roots if item.get("structural_defense") is True
    ]
    assert {
        structural_choice(learner_key(LEARNER), sequence, qualified)["game_id"]
        for sequence in (0, 2)
    } == {2, 5}
    # Priority cycles do not consume the legacy fallback cursor. With the
    # structural root in the middle hash slot, fallback cycles still visit all
    # three checked roots rather than repeating that same slot forever.
    from chess_coach import style_schedule_store

    ranked = {
        checks[0]["position_id"]: 0,
        checks[-1]["position_id"]: 1,
        checks[1]["position_id"]: 2,
    }

    def fixed_rank(_key, _kind, game, position):
        return (game, ranked.get(position, 0))

    control = game_candidates(db, games[0][0], "white")[0]

    def cycle_allocation(database, _learner, key, sequence):
        selected, count, _unknown = choose_target(database, key, sequence, same_game_roots)
        structural = bool(sequence % 2 == 0 and count and selected)
        return (
            {"structural_target_selected": structural},
            (("target", selected), ("control", control)),
            same_game_roots,
        )

    positions = []
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.style_schedule_rotation.rank", fixed_rank)
        patch.setattr(style_schedule_store, "allocate", cycle_allocation)
        patch.setattr(
            style_schedule_store, "discover", lambda *_args: (None, None, "unavailable", 0)
        )
        patch.setattr(style_schedule_store, "insert_protection", lambda *_args: None)
        for _ in range(6):
            with history_budget():
                cycle = style_schedule_store.create_cycle(db, LEARNER)
            positions.append(
                db.connection.execute(
                    "SELECT position_id FROM style_schedule_slots WHERE cycle_id=? AND kind=?",
                    (cycle, "target"),
                ).fetchone()[0]
            )
    cursor_rows = dict(
        db.connection.execute(
            "SELECT kind,next_index FROM style_schedule_rotation WHERE learner_key=? AND game_id IN (?,?)",
            (learner_key(LEARNER), combined_game["id"], control["game_id"]),
        ).fetchall()
    )
    assert cursor_rows == {"target": 3, "control": 6}

    # A targeted control uses the durable cycle sequence without advancing
    # the ordinary-control rotation cursor.
    def center_cycle(*_args):
        return (
            {"early_center_policy": "early-center-v1", "early_center_targeted": True},
            (("target", None), ("control", control)),
            [control],
        )

    with monkeypatch.context() as patch:
        patch.setattr(style_schedule_store, "allocate", center_cycle)
        patch.setattr(style_schedule_store, "next_sequence", lambda *_: (learner_key(LEARNER), 9))
        patch.setattr(
            style_schedule_store, "discover", lambda *_args: (None, None, "unavailable", 0)
        )
        patch.setattr(style_schedule_store, "insert_protection", lambda *_args: None)
        with history_budget():
            center_id = style_schedule_store.create_cycle(db, LEARNER)
    from chess_coach.style_purpose_slots import slots as purpose_slots

    persisted, _ = purpose_slots(db, LEARNER)
    assert next(
        row for row in persisted if row["cycle_id"] == center_id and row["kind"] == "control"
    )["early_center_target"]
    assert (
        db.connection.execute(
            "SELECT next_index FROM style_schedule_rotation WHERE learner_key=? AND game_id=? AND kind='control'",
            (learner_key(LEARNER), control["game_id"]),
        ).fetchone()[0]
        == 6
    )
    assert positions[::2] == [checks[-1]["position_id"]] * 3
    assert positions[1::2] == [
        checks[0]["position_id"],
        checks[-1]["position_id"],
        checks[1]["position_id"],
    ]
    fallback, coverage = prioritize(db, games, 1)
    assert fallback[0][0]["id"] == 1 and not coverage["nomination_prioritized"]
    fallback, _ = prioritize(db, games, 3)
    assert fallback[0][0]["id"] == 2
    db.connection.execute("DELETE FROM positions WHERE game_id=2 AND ply=4")
    ordered, coverage = prioritize(db, games, 0)
    assert ordered[0][0]["id"] == 1 and coverage["nomination_unknown_games"] == 1
    assert coverage["nomination_games"] == 0
    # A deadline during a game leaves that game and the rest unchecked.
    calls = iter((False, True, True))
    with monkeypatch.context() as patch:
        patch.setattr(style_schedule_nomination, "reached", lambda: next(calls))
        patch.setattr(style_schedule_nomination_game, "reached", lambda: next(calls))
        _, coverage = prioritize(db, games, 0)
    assert coverage["nomination_unknown_games"] == 0
    assert coverage["nomination_unchecked_games"] == 2
    db.close()

    # A 500-unit scan can replay only one 130-ply game. Reserved starts
    # must nevertheless visit both games rather than only even offsets.
    rotation_db = Database(":memory:")
    rotation_db.initialize()
    for label, prefix in (
        ("ordinary", ["e2e4", "e7e5"]),
        ("center", ["e2e4", "d7d5", "e4d5", "d8d5"]),
    ):
        game = chess.pgn.Game()
        game.headers.update(
            {
                "Event": label,
                "White": LEARNER,
                "Black": OPPONENT,
                "Result": "*",
                "UTCDate": "2026.01.01",
                "UTCTime": "00:00:00",
            }
        )
        board = game.board()
        node = game
        moves = prefix + ["g1f3", "g8f6", "f3g1", "f6g8"] * 33
        for text in moves[:130]:
            move = board.parse_uci(text)
            node = node.add_variation(move)
            board.push(move)
        ingest_pgn(rotation_db, str(game))
    rotation_games = [
        (rotation_db.connection.execute("SELECT * FROM games WHERE id=?", (i,)).fetchone(), "white")
        for i in (1, 2)
    ]
    for sequence, expected in ((1, 1), (5, 2), (9, 1), (13, 2)):
        with history_budget() as budget:
            budget["limit"] = 500
            ordered, _ = prioritize(rotation_db, rotation_games, sequence)
            nominated, _, _, exhausted, replayed = read_games(rotation_db, ordered, 0)
            assert ordered[0][0]["id"] == expected and replayed == 1 and exhausted
            assert budget["used"] == 500
            assert any(item["early_center"] for item in nominated) == (expected == 2)

    # The bounded advisory pass can put a feasible check/center pair ahead of a
    # long unrelated game. Full replay remains the source of both slots.
    game = chess.pgn.Game()
    game.headers.update(
        {
            "Event": "independent check",
            "White": LEARNER,
            "Black": OPPONENT,
            "Result": "*",
            "UTCDate": "2026.01.01",
            "UTCTime": "00:00:01",
        }
    )
    board = game.board()
    node = game
    moves = ["d2d4", "c7c6", "e2e4", "d8a5", "e1e2"]
    moves += ["g8f6", "g1f3", "f6g8", "f3g1"] * 14
    for text in moves[:60]:
        move = board.parse_uci(text)
        node = node.add_variation(move)
        board.push(move)
    ingest_pgn(rotation_db, str(game))
    check_game = rotation_db.connection.execute("SELECT * FROM games WHERE id=3").fetchone()
    paired_games = [*rotation_games, (check_game, "white")]
    for sequence in (1, 5):
        with monkeypatch.context() as patch:
            patch.setattr(
                style_schedule_candidates,
                "recent_games",
                lambda *_args, **_kwargs: (paired_games, {"game_limit_reached": False}),
            )
            with history_budget() as budget:
                budget["limit"] = 500
                coverage, slots, replayed = allocate(rotation_db, LEARNER, "key", sequence)
                assert coverage["early_center_nomination_prioritized"]
                assert coverage["early_center_nomination_games"] >= 1
                assert coverage["reconstructed_games"] == 2 and budget["used"] <= 500
                target, control = slots[0][1], slots[1][1]
                assert target["game_id"] == 3 and target["in_check"]
                assert control["game_id"] == 2 and control["early_center"]
                assert target["game_id"] != control["game_id"] and replayed
    with history_budget() as budget:
        budget["limit"] = 350
        fallback, coverage = prioritize(rotation_db, paired_games, 1)
        assert fallback[0][0]["id"] == 1
        assert not coverage["early_center_nomination_prioritized"]
    unchanged, coverage = prioritize(rotation_db, paired_games, 3)
    assert unchanged[0][0]["id"] == 2
    assert not coverage["early_center_nomination_prioritized"]
    # No checked target is needed to keep a verified early control available.
    with monkeypatch.context() as patch:
        patch.setattr(
            style_schedule_candidates,
            "recent_games",
            lambda *_args, **_kwargs: (
                list(reversed(rotation_games)),
                {"game_limit_reached": False},
            ),
        )
        with history_budget() as budget:
            budget["limit"] = 500
            coverage, slots, _ = allocate(rotation_db, LEARNER, "key", 1)
            assert slots[0][1] is None and slots[1][1]["early_center"]
            assert coverage["early_center_targeted"]
        patch.setattr(style_schedule_nomination_game, "identity", lambda *_args: None)
        with history_budget() as budget:
            budget["limit"] = 500
            coverage, slots, _ = allocate(rotation_db, LEARNER, "key", 1)
            assert slots[1][1] is not None and not coverage["early_center_targeted"]

    # When a center game also has a checked turn, a distinct checked target
    # keeps the independently replayed center candidate available for control.
    from chess_coach import style_schedule_target

    center = {
        "game_id": 2,
        "position_id": 1,
        "early_center": True,
        "in_check": False,
        "status": "ready",
        "structural_defense": None,
    }
    own_check = {**center, "position_id": 2, "early_center": False, "in_check": True}
    separate_check = {**own_check, "game_id": 3}
    with monkeypatch.context() as patch:
        patch.setattr(style_schedule_target, "choose", lambda _db, _key, _kind, rows: rows[0])
        target, _, _ = style_schedule_target.target(
            rotation_db, "key", 1, [center, own_check, separate_check]
        )
        assert target["game_id"] == 3
        unknown_check = {**separate_check, "status": "unknown"}
        target, _, _ = style_schedule_target.target(
            rotation_db, "key", 1, [center, own_check, unknown_check]
        )
        assert target["game_id"] == 2
        known_center = {**center, "_game_key": "a"}
        second_center = {**center, "game_id": 3, "_game_key": "b"}
        unknown_check = {**own_check, "game_id": 4, "_game_key": None}
        known_check = {**own_check, "_game_key": "a"}
        targets = [unknown_check, known_check, known_center, second_center]
        target, _, _ = style_schedule_target.target(rotation_db, "key", 1, targets)
        assert target["game_id"] == 2
        target, _, _ = style_schedule_target.target(
            rotation_db, "key", 1, [unknown_check, known_center, second_center]
        )
        assert target["game_id"] == 4
        target, _, _ = style_schedule_target.target(rotation_db, "key", 3, targets)
        assert target["game_id"] == 4
    rotation_db.close()

    # Cosmetic reimports are one game even when each contains both an early
    # center choice and a checked turn. The independent check still fits.
    duplicate_db = Database(":memory:")
    duplicate_db.initialize()

    def padded_game(event, prefix, length=120):
        game = chess.pgn.Game()
        game.headers.update(
            {
                "Event": event,
                "White": LEARNER,
                "Black": OPPONENT,
                "Result": "*",
                "UTCDate": "2026.01.01",
                "UTCTime": "00:00:00",
            }
        )
        board, node = game.board(), game
        moves = prefix + ["g8f6", "g1f3", "f6g8", "f3g1"] * 34
        for text in moves[:length]:
            move = board.parse_uci(text)
            node = node.add_variation(move)
            board.push(move)
        return str(game)

    both = padded_game(
        "original",
        [
            "e2e4",
            "d7d5",
            "e4d5",
            "d8d5",
            "b1c3",
            "d5e5",
            "f1e2",
        ],
    )
    duplicate = both.replace('[Event "original"]', '[Event "cosmetic copy"]')
    duplicate = duplicate.replace('[Site "?"]', '[Site "https://example.invalid/copy"]')
    duplicate = duplicate.replace("1. e4", "1. e4 {comment} ", 1)
    same_context = padded_game("same context", ["d2d4", "c7c6", "e2e4", "d8a5", "e1e2"])
    separate = same_context.replace(OPPONENT, "independent_opponent")
    for pgn in (both, duplicate, separate, same_context):
        ingest_pgn(duplicate_db, pgn)
    duplicate_games = [
        (
            duplicate_db.connection.execute("SELECT * FROM games WHERE id=?", (i,)).fetchone(),
            "white",
        )
        for i in (1, 2, 3)
    ]
    from chess_coach.mastery_game_lookup import decisions_for_game

    identities = {}
    with history_budget() as budget:
        budget["limit"] = 500
        prioritize(duplicate_db, duplicate_games, 1, identities=identities)
    verified = decisions_for_game(duplicate_db, 1, LEARNER)
    assert verified and identities[1] == next(iter(verified.values()))["game_key"]
    assert identities[1] == identities[2] != identities[3]
    # The original import can leave the recent ten while a cosmetic alias remains.
    duplicate_key = learner_key(LEARNER)
    duplicate_db.connection.execute(
        """INSERT INTO style_schedule_cycles(learner_key,sequence,coverage_json)
        VALUES(?,1,'{"early_center_policy":"early-center-v1","early_center_targeted":true}')""",
        (duplicate_key,),
    )
    old_position = duplicate_db.connection.execute(
        "SELECT id FROM positions WHERE game_id=1 ORDER BY ply LIMIT 1"
    ).fetchone()[0]
    duplicate_db.connection.execute(
        """INSERT INTO style_schedule_slots(cycle_id,kind,game_id,position_id,status,detail)
        VALUES(1,'control',1,?,'ready','eligible')""",
        (old_position,),
    )
    alias_position = duplicate_db.connection.execute(
        "SELECT id FROM positions WHERE game_id=2 ORDER BY ply LIMIT 1"
    ).fetchone()[0]
    independent_position = duplicate_db.connection.execute(
        "SELECT id FROM positions WHERE game_id=3 ORDER BY ply LIMIT 1"
    ).fetchone()[0]
    from chess_coach.style_schedule_fresh import available as fresh_available

    alias = {"game_id": 2, "position_id": alias_position, "_game_key": identities[2]}
    independent = {"game_id": 3, "position_id": independent_position, "_game_key": identities[3]}
    same_game = duplicate_db.connection.execute("SELECT * FROM games WHERE id=4").fetchone()
    same_key = style_schedule_nomination_game.inspect(
        duplicate_db, same_game, "white", center=True
    )[-1]
    same_position = duplicate_db.connection.execute(
        "SELECT id FROM positions WHERE game_id=4 ORDER BY ply LIMIT 1"
    ).fetchone()[0]
    same = {"game_id": 4, "position_id": same_position, "_game_key": same_key}
    assert same_key not in (identities[2], identities[3])
    candidates, keys = [alias, independent, same], {2: identities[2], 3: identities[3], 4: same_key}
    with history_budget() as budget:
        budget["limit"] = 500
        assert fresh_available(duplicate_db, duplicate_key, candidates, keys) == [independent]
        assert budget["used"] == 0
    duplicate_db.connection.execute("SAVEPOINT contradictory_prior")
    duplicate_db.connection.execute("UPDATE positions SET uci='d2d4' WHERE game_id=1 AND ply=1")
    assert decisions_for_game(duplicate_db, 1, LEARNER) is None
    assert fresh_available(duplicate_db, duplicate_key, candidates, keys) == [independent]
    duplicate_db.connection.execute("ROLLBACK TO contradictory_prior")
    duplicate_db.connection.execute("RELEASE contradictory_prior")
    with monkeypatch.context() as patch:
        patch.setattr(
            style_schedule_candidates,
            "recent_games",
            lambda *_args, **_kwargs: (duplicate_games, {"game_limit_reached": False}),
        )
        with history_budget() as budget:
            budget["limit"] = 500
            coverage, slots, replayed = allocate(duplicate_db, LEARNER, "key", 1)
            assert coverage["early_center_nomination_prioritized"]
            assert coverage["reconstructed_games"] == 2 and coverage["duplicate_games"] == 1
            assert budget["used"] == 480 and replayed
            target, control = slots[0][1], slots[1][1]
            assert target["game_id"] == 3 and control["game_id"] == 1
            assert target["_game_key"] != control["_game_key"] and control["early_center"]
    with history_budget() as budget:
        budget["limit"] = 500
        _items, _skipped, duplicates, exhausted, reconstructed = read_games(
            duplicate_db, duplicate_games, 0
        )
        assert duplicates == 0 and reconstructed == 2 and exhausted and budget["used"] == 500
    duplicate_db.close()

    # Reuse only the verified in-process boards, so both jobs fit the old 2,000-unit cap.
    from contextlib import nullcontext

    from chess_coach import purpose_worker
    from chess_coach.purpose_request import create as request_purpose

    budget_db = Database(":memory:")
    budget_db.initialize()
    prefix = ["e2e4", "d7d5", "e4d5", "d8d5", "b1c3", "d5e5", "f1e2"]
    for size in (135, 18):
        ingest_pgn(budget_db, padded_game(f"budget-{size}", prefix, size))
    decisions = [
        budget_db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=3", (game_id,)
        ).fetchone()[0]
        for game_id in (1, 2)
    ]

    def configuration(*_args, **kwargs):
        return None, {
            "engine_path": "fixture",
            "purpose_policy": kwargs.get("policy", "candidate-comparison-v1"),
        }

    def execute(_db, snapshot, _config, _deadline):
        snapshot["board"].push(next(iter(snapshot["board"].legal_moves)))
        return "complete", "comparable", {}

    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.purpose_request.configuration", configuration)
        patch.setattr("chess_coach.purpose_current.configuration", configuration)
        patch.setattr(purpose_worker, "deep_lock", lambda *_: nullcontext())
        patch.setattr(purpose_worker, "execute", execute)
        with history_budget() as budget:
            budget["used"] = 888
            target = request_purpose(budget_db, decisions[0], LEARNER)
            assert (
                purpose_worker.run(budget_db, target["request_id"], LEARNER)["status"] == "complete"
            )
            assert budget["used"] == 1428
            control = request_purpose(budget_db, decisions[1], LEARNER, policy=EARLY_CENTER)
            assert (
                purpose_worker.run(budget_db, control["request_id"], LEARNER)["status"]
                == "complete"
            )
            assert budget["used"] == 1500

        first = budget_db.connection.execute(
            "SELECT id FROM positions WHERE game_id=2 AND ply=1"
        ).fetchone()[0]
        stale = request_purpose(budget_db, first, LEARNER)

        def changed(db, _snapshot, _config, _deadline):
            db.connection.execute("UPDATE positions SET uci='d2d4' WHERE game_id=2 AND ply=1")
            db.connection.commit()
            return "complete", "comparable", {}

        patch.setattr(purpose_worker, "execute", changed)
        assert purpose_worker.run(budget_db, stale["request_id"], LEARNER)["status"] == "stale"

        def changed_during_create(db, _snapshot, _engine_path, policy):
            db.connection.execute("UPDATE positions SET uci='d2d4' WHERE game_id=1 AND ply=1")
            db.connection.commit()
            return configuration(policy=policy)[1]

        patch.setattr("chess_coach.purpose_request.configured", changed_during_create)
        import pytest

        with pytest.raises(ValueError, match="verified source changed"):
            request_purpose(budget_db, decisions[0], LEARNER)
    budget_db.close()
    _double_mate_index_workflow(tmp_path, monkeypatch)
    _single_discovery_mate_workflow(tmp_path, monkeypatch)
    _skewer_index_workflow(tmp_path, monkeypatch)
    _pawn_activity_index_workflow(tmp_path, monkeypatch)
    _pawn_endgame_index_workflow(tmp_path, monkeypatch)
    _back_rank_index_workflow(tmp_path, monkeypatch)
    _short_mate_index_workflow(tmp_path, monkeypatch)
    _immediate_mate_index_workflow(tmp_path, monkeypatch)
    _mate_defense_index_workflow(tmp_path, monkeypatch)
    _opening_fit_route(monkeypatch, tmp_path)
    _forcing_response_index_workflow(tmp_path, monkeypatch)


def test_report_engine_digest_reuse_and_freshness(tmp_path, monkeypatch):
    import hashlib
    import os
    from pathlib import Path

    import pytest

    import chess_coach.engine_report_cache as digest_cache
    import chess_coach.style_report as report_module
    from chess_coach.analysis_configuration import engine_config

    binary = tmp_path / "engine"
    binary.write_bytes(b"first")
    binary.chmod(0o700)
    db = Database(":memory:")
    db.initialize()
    real_digest = hashlib.file_digest
    hashed = []

    def counted(file, algorithm):
        hashed.append(True)
        return real_digest(file, algorithm)

    def configure():
        return engine_config(binary, 100, None, None, 2, 1, 16, {})["engine_sha256"]

    real_open = Path.open
    denied = False

    def open_checked(path, *args, **kwargs):
        if denied and path == binary:
            raise PermissionError("synthetic unavailable engine")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(digest_cache.hashlib, "file_digest", counted)
    monkeypatch.setattr(Path, "open", open_checked)

    def exercise(_db, _learner, *, max_games):
        nonlocal denied
        first = configure()
        assert configure() == first and len(hashed) == 1
        previous = binary.stat()
        binary.write_bytes(b"other")
        os.utime(binary, ns=(previous.st_atime_ns, previous.st_mtime_ns))
        changed = configure()
        assert changed != first and len(hashed) == 2
        replacement = tmp_path / "replacement"
        replacement.write_bytes(b"third")
        replacement.chmod(0o700)
        replacement.replace(binary)
        assert configure() != changed and len(hashed) == 3
        denied = True
        with pytest.raises(PermissionError):
            configure()
        denied = False
        binary.write_bytes(b"forth")
        real_hash = digest_cache._digest

        def changing(file):
            value = real_hash(file)
            binary.write_bytes(b"final")
            return value

        with monkeypatch.context() as patch:
            patch.setattr(digest_cache, "_digest", changing)
            with pytest.raises(OSError, match="changed"):
                configure()
        assert configure() != changed and len(hashed) == 5
        binary.write_bytes(b"before")
        new_binary = tmp_path / "new-engine"
        new_binary.write_bytes(b"after")
        new_binary.chmod(0o700)

        def replacing(file):
            value = real_hash(file)
            new_binary.replace(binary)
            return value

        with monkeypatch.context() as patch:
            patch.setattr(digest_cache, "_digest", replacing)
            with pytest.raises(OSError, match="changed"):
                configure()
        configure()
        assert len(hashed) == 7
        return {"max_games": max_games}

    monkeypatch.setattr(report_module, "_style_report", exercise)
    assert report_module.style_report(db, LEARNER, max_games=1) == {"max_games": 1}
    configure()
    configure()
    assert len(hashed) == 9
    db.close()


def _double_mate_index_workflow(tmp_path, monkeypatch):
    """Bind double-check mate certificates through the immutable public index."""
    import base64
    import contextlib
    import hashlib
    import random
    import sqlite3
    import subprocess
    import time

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_double_mate_game as double_game
    import chess_coach.opening_public_mate_example as mate_example
    import chess_coach.ops_opening_profile as profile_cli
    from chess_coach.fact_fingerprint import canonical, digest
    from chess_coach.objective_short_history import history_hash
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_profile_cli_db import private_database
    from chess_coach.opening_public_double_mate import evaluate
    from chess_coach.opening_public_double_mate_example import classify
    from chess_coach.opening_public_double_mate_game import inspect
    from chess_coach.opening_public_double_mate_policy import policy
    from chess_coach.opening_public_fork_later import bound
    from chess_coach.opening_public_proof_coverage import _selected
    from chess_coach.opening_public_proof_current import confirm
    from chess_coach.opening_public_proof_source import binding
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot
    from chess_coach.style_schedule_budget import history_budget

    tail = (
        "Nc3 dxe4 Nxe4 Nf6 Qd3 e5 dxe5 Qa5+ Bd2 Qxe5 O-O-O Nxe4 "
        "h3 g6 h4 Bg7 a3 Qc7 Qd8+ Kxd8 b3 Re8 Bg5#"
    )
    lines = (f"e4 c6 d4 d5 {tail}", f"d4 c6 e4 d5 {tail}")
    games = []
    for index, line in enumerate(lines):
        board = chess.Board()
        for san in line.split():
            board.push_san(san)
        assert board.is_checkmate() and len(board.move_stack) == 27
        game = chess.pgn.Game.from_board(board)
        game.headers.update(
            Event="Rated Blitz game",
            White=f"Reference {index}-{1100 + index}",
            Black=f"Peer {index}-{1100 + index}",
            Result="1-0",
            Date="2026.10.01",
            TimeControl="600+0",
            WhiteElo="1700",
            BlackElo="1650",
        )
        games.append((game, [move.uci() for move in board.move_stack]))

    generic = (
        "e2e4 e7e5 f1c4 b8c6 d2d3 g8f6 b1c3 f8c5 g1f3 d7d6 "
        "h2h3 h7h6 a2a3 a7a6 b2b3 b7b6 c1b2 c8b7 f3h4 f6h7 "
        "a3a4 a6a5 b3b4 b6b5 g2g3 a8a7 h1g1 h8g8 d1h5 c6d4 h5f7"
    )
    generic_moves = generic.split()
    generic_board = chess.Board()
    for uci in generic_moves:
        generic_board.push_uci(uci)
    assert generic_board.is_checkmate()
    generic_before = generic_board.copy(stack=True)
    generic_before.pop()
    assert classify(generic_before, time.monotonic() + 20) == []
    generic_game = chess.pgn.Game.from_board(generic_board)
    generic_game.headers.update(
        Event="Rated Blitz game",
        White="Reference 2-1102",
        Black="Peer 2-1102",
        Result="1-0",
        Date="2026.10.01",
        TimeControl="600+0",
        WhiteElo="1700",
        BlackElo="1650",
    )
    cycle = ["g1f3", "g8f6", "f3g1", "f6g8"]
    repeated_moves = generic_moves[:2] + cycle + generic_moves[2:4] + cycle + generic_moves[4:]
    repeated_board = chess.Board()
    for uci in repeated_moves:
        repeated_board.push_uci(uci)
    assert repeated_board.is_checkmate()
    repeated = chess.pgn.Game.from_board(repeated_board)
    repeated.headers.update(
        Event="Rated Blitz game",
        White="Reference 3-1103",
        Black="Peer 3-1103",
        Result="1-0",
        Date="2026.10.01",
        TimeControl="600+0",
        WhiteElo="1700",
        BlackElo="1650",
    )

    root = tmp_path / "public-double-mate"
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
            White="learner",
            Black="synthetic peer",
            UTCDate="2026.01.02",
            UTCTime="12:06:00",
            TimeControl="600+0",
        )
        ingest_pgn(db, str(owned))
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        position_id = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=1", (game_id,)
        ).fetchone()[0]
        classify_game(db, game_id, version=VERSION, source_url=SOURCE)
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        owned.headers.update(White="Reference 0-1100", Black="Peer 0-1100")
        text = "\n\n".join([*(str(game) for game, _ in games), str(generic_game), str(repeated)])
        noise = base64.b64encode(random.Random(1064).randbytes(1_400_000)).decode()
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
                    "ETag": '"synthetic-double-mate"',
                },
                content=prefix,
                request=request,
            )

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            acquire(root, "learner", client=client)
        assert build_recent(root, "learner")["accepted"] == 4
        assert build_history(root, "learner")["accepted"] == 4
        start = time.monotonic()
        deadline = start + 30
        with private_database(root, "learner", database=db_path) as read_db:
            version = read_db.connection.execute("PRAGMA data_version").fetchone()[0]
            with history_budget(deadline=deadline):
                base, index = binding(
                    read_db, root, "learner", game_id, position_id, "d2d4", deadline
                )
            full = bound(root, "learner", deadline)
            assert base["reference"]["license"] == "CC0-1.0"
            assert base["reference"]["source_sha256"] == hashlib.sha256(prefix).hexdigest()
            assert full[1] == hashlib.sha256(full[0][0].read_bytes()).hexdigest()
            selected = policy(base, full[1], "initial")
            result, _, _ = evaluate(full[0], selected, start, start + 20)
            confirm(
                read_db,
                root,
                "learner",
                game_id,
                position_id,
                "d2d4",
                deadline,
                base,
                index,
                full,
                version,
            )
        for label, (_, moves) in zip(("played", "alternative"), games, strict=True):
            branch = result[label]
            expected = 3 if label == "played" else 1
            assert branch["eligible"] == branch["selected"] == expected
            assert branch["analyzed"] == expected - int(label == "played")
            assert branch["supported"] == 1
            assert branch["unsupported"] == branch["censored"] == int(label == "played")
            assert branch["preparation_incomplete"] == int(label == "played")
            example = branch["example"]
            assert example["ply"] == 27 and example["recorded_mate"]
            board = chess.Board()
            for uci in moves[:26]:
                board.push_uci(uci)
            assert example["side_to_move"] == ("white" if board.turn else "black")
            assert example["full_history_sha256"] == digest(canonical(moves))
            assert [item["move"] for item in example["alternatives"]] == ["d2g5"]
            for item in example["alternatives"]:
                assert item["status"] == "correct" and item["reason"] == "immediate_checkmate"
                assert item["history_hash"] == history_hash(board)
                assert item["checkers"] == ["d1", "g5"]
                assert item["discoveries"]
                for proof in item["discoveries"]:
                    assert proof["slider"] == "d1" and proof["target"] == "d8"
                    assert proof["moved_from"] == "d2" and proof["moved_to"] == "g5"
                    assert proof["mate"] and proof["double_check"]
                    assert proof["legal_replies"] == 0 and proof["branches"] == []
            with sqlite3.connect(full[0][0].as_uri() + "?mode=ro&immutable=1", uri=True) as indexed:
                stored = indexed.execute(
                    "SELECT identity,moves FROM histories WHERE game_id=?", (example["record"],)
                ).fetchone()
            assert stored[0] == example["source_identity"]
            assert json.loads(stored[1]) == moves and example["record_hash"]
        selected_binding = {**selected, "index_sha256": full[1]}
        with sqlite3.connect(full[0][0].as_uri() + "?mode=ro&immutable=1", uri=True) as indexed:
            rows, _ = _selected(indexed, selected_binding, "e2e4", start + 20)
            generic_row = next(
                row
                for row in rows
                if json.loads(
                    indexed.execute(
                        "SELECT moves FROM histories WHERE game_id=?", (row[0],)
                    ).fetchone()[0]
                )
                == generic_moves
            )
            generic_observation = inspect(
                indexed, generic_row, selected_binding, "e2e4", start, start + 20
            )
        assert generic_observation["analyzed"] == 1 and generic_observation["example"] is None
        continuation = policy(base, full[1], "continuation")
        later_start = time.monotonic()
        later, _, _ = evaluate(full[0], continuation, later_start, later_start + 20)
        for label, branch in later.items():
            expected = 2 if label == "played" else 1
            assert branch["status"] == "incomplete"
            assert branch["ended_before_window"] == expected
            assert branch["unsupported"] == int(label == "played")
            assert branch["preparation_incomplete"] == expected + int(label == "played")
            assert branch["censored"] == 0
            assert branch["example"] is None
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
            "d2d4",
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
                    "double_mate",
                    "--fork-window",
                    window,
                ],
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            prepared = json.loads(output.getvalue())
            assert prepared["version"] == "public-opening-double-check-mate-v1"
            assert prepared["double_mate_policy"]["window"] == window
            for label, branch in prepared["branches"].items():
                if window == "initial":
                    assert branch["supported"] == 1
                    assert branch["unsupported"] == branch["censored"] == int(label == "played")
                else:
                    assert branch["ended_before_window"] == (2 if label == "played" else 1)
                    assert branch["example"] is None
        patch.setattr(
            sys,
            "argv",
            [
                *args,
                "--prepare-public-forks",
                "--proof-kind",
                "double_mate",
            ],
        )
        with pytest.raises(SystemExit, match="Opening profile unavailable"):
            profile_cli.main()

        def forbidden(*_args, **_kwargs):
            pytest.fail("proof, engine, provider, or learning on private read")

        with patch.context() as read:
            read.setattr(double_game, "classify", forbidden)
            read.setattr(mate_example, "judge", forbidden)
            read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
            read.setattr(httpx.Client, "send", forbidden)
            read.setattr(mastery, "update_mastery", forbidden)
            read.setattr(objective_worker, "process", forbidden)
            read.setattr(sys, "argv", [*args, "--proof-kind", "double_mate"])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            shown = json.loads(output.getvalue())["public_preparation"]
            assert shown["double_mate_status"] == "prepared"
            assert shown["branches"]["played"]["supported"] == 1
            assert shown["branches"]["alternative"]["supported"] == 1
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
            page = client.get(
                route,
                query_string={
                    "reference": "recent",
                    "alternative": "d2d4",
                    "proof_kind": "double_mate",
                },
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert page.status_code == 200
            assert b"Prepared public double-check mates" in page.data
            assert page.data.count(b"Public double-check mate example") == 2
            assert b"White is to move" in page.data and b"Bg5#" in page.data
            assert b"bishop moves from d2 to g5" in page.data
            assert b"rook on d1 toward the king on d8" in page.data
            assert b"defender no legal reply" in page.data
            prefix_path = planning / PREFIX_NAME
            original_prefix = prefix_path.read_bytes()
            artifacts = set(planning.glob("opening-public-proof-*.json"))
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
                    query_string={
                        "reference": "recent",
                        "alternative": "d2d4",
                        "proof_kind": "double_mate",
                    },
                    base_url="https://coach.invalid",
                    headers={"Tailscale-User-Login": "fixture"},
                )
                assert stale.status_code == 200
                assert b"No current double-check mate preparation" in stale.data
                assert b"Public double-check mate example" not in stale.data
            finally:
                with prefix_path.open("r+b") as stream:
                    stream.write(original_prefix[:1])
                prefix_path.chmod(0o400)
            assert prefix_path.read_bytes() == original_prefix
            assert set(planning.glob("opening-public-proof-*.json")) == artifacts
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before
        print("double_mate_index_gate=passed")


def _single_discovery_mate_workflow(tmp_path, monkeypatch):
    """Qualify a single-check discovery on both licensed indexed branches."""
    import base64
    import contextlib
    import hashlib
    import random
    import subprocess
    import time

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_discovery_mate_game_scan as source_game
    import chess_coach.opening_public_discovery_mate_scan as root_scan
    import chess_coach.ops_opening_profile as profile_cli
    from chess_coach.fact_fingerprint import canonical, digest
    from chess_coach.objective_short_history import history_hash
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_profile_cli_report import report
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot

    lines = (
        "f3 e5 g4 Nf6 a3 Nh5 a4 Ng3 b3 Qh4 b4 Ne4#",
        "f3 d5 g4 e6 a3 Nf6 a4 Nh5 b3 Ng3 b4 Qh4 c3 Ne4#",
    )

    def game(line, white, black):
        board = chess.Board()
        for san in line.split():
            board.push_san(san)
        assert board.is_checkmate() and len(board.checkers()) == 1
        value = chess.pgn.Game.from_board(board)
        value.headers.update(
            Event="Rated Blitz game",
            White=white,
            Black=black,
            Result="0-1",
            Date="2026.10.01",
            UTCDate="2026.10.01",
            UTCTime="12:06:00",
            TimeControl="600+0",
            WhiteElo="1650",
            BlackElo="1700",
        )
        return board, value

    root = tmp_path / "public-single-discovery-mate"
    planning, data = root / ".runtime" / "planning", root / ".runtime" / "data"
    planning.mkdir(parents=True, mode=0o700)
    data.mkdir(mode=0o700)
    db_path = data / "synthetic.sqlite"
    with monkeypatch.context() as patch:
        patch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        db = Database(db_path)
        db.initialize()
        import_snapshot(db)
        _, owned = game("f3 e5 g4 Qh4#", "synthetic peer", "learner")
        ingest_pgn(db, str(owned))
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        position_id = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=2", (game_id,)
        ).fetchone()[0]
        classify_game(db, game_id, version=VERSION, source_url=SOURCE)
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        public = [str(game(line, f"Peer {n}", f"Reference {n}")[1]) for n, line in enumerate(lines)]
        noise = base64.b64encode(random.Random(795).randbytes(1_400_000)).decode()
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
                    "ETag": '"synthetic-single-discovery"',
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
            "d7d5",
            "--reference",
            "recent",
            "--proof-kind",
            "discovery_mate",
        ]
        assert (
            report(
                root,
                "learner",
                game_id,
                position_id,
                "d7d5",
                "recent",
                proof_kind="discovery_mate",
            )["public_preparation"]
            is None
        )
        patch.setattr(sys, "argv", [*args, "--prepare-public"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            profile_cli.main()
        prepared = json.loads(output.getvalue())
        assert prepared["version"] == "public-opening-single-discovered-mate-v1"
        assert prepared["discovery_mate_policy"]["root_limit"] == 100
        assert prepared["discovery_mate_policy"]["root_order"] == "uci"
        assert prepared["reference"]["license"] == "CC0-1.0"
        assert prepared["reference"]["source_sha256"] == hashlib.sha256(prefix).hexdigest()
        for label, branch in prepared["branches"].items():
            assert label in {"played", "alternative"}
            assert branch["eligible"] == branch["selected"] == branch["supported"] == 1
            value = branch["example"]
            text = {"played": lines[0], "alternative": lines[1]}[label]
            final, _ = game(text, "Peer", "Reference")
            moves = [move.uci() for move in final.move_stack]
            board = chess.Board()
            for uci in moves[: value["ply"] - 1]:
                board.push_uci(uci)
            assert value["history_hash"] == history_hash(board)
            assert value["full_history_sha256"] == digest(canonical(moves))
            assert value["recorded_uci"] == moves[value["ply"] - 1]
            assert value["roots_unvisited"] == 0
            assert value["roots_checked"] == board.legal_moves.count()
            assert any(
                answer["recorded"] and answer["move"] == "g3e4" for answer in value["alternatives"]
            )
            for answer in value["alternatives"]:
                replay = board.copy(stack=True)
                move = replay.parse_uci(answer["move"])
                replay.push(move)
                assert replay.is_checkmate() and len(replay.checkers()) == 1
                king = replay.king(replay.turn)
                assert king is not None
                for proof in answer["discoveries"]:
                    assert proof["mate"] and not proof["double_check"]
                    assert proof["slider"] == chess.square_name(next(iter(replay.checkers())))
                    assert proof["target"] == chess.square_name(king)
                    assert proof["slider"] != chess.square_name(move.to_square)

        # Expiration after a real checked root retains its certificate.
        board, _ = game(lines[0], "Peer", "Reference")
        recorded = board.pop()
        original = root_scan.qualify
        before_fen, before_stack = board.fen(en_passant="fen"), tuple(board.move_stack)
        state = {"found": False}

        def interrupt_after_one(position, move, played, start, deadline):
            if state["found"]:
                raise TimeoutError("fixture deadline after certificate")
            result = original(position, move, played, start, deadline)
            state["found"] = result is not None
            return result

        started = time.monotonic()
        with patch.context() as interrupted:
            interrupted.setattr(root_scan, "qualify", interrupt_after_one)
            answers, checked, remaining, stopped = root_scan.inspect(
                board, recorded, started, started + 20
            )
        assert state["found"] and stopped and checked and remaining
        assert answers and answers[0]["reason"] == "immediate_checkmate"
        assert board.fen(en_passant="fen") == before_fen and tuple(board.move_stack) == before_stack
        expired = root_scan.inspect(board, recorded, time.monotonic() - 2, time.monotonic() - 1)
        assert not expired[0] and expired[1] == 0 and expired[2] and expired[3]

        def forbidden(*_args, **_kwargs):
            pytest.fail("proof, engine, provider, or learning on private read")

        with patch.context() as read:
            read.setattr(source_game, "inspect_roots", forbidden)
            read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
            read.setattr(httpx.Client, "send", forbidden)
            read.setattr(mastery, "update_mastery", forbidden)
            read.setattr(objective_worker, "process", forbidden)
            shown = report(
                root,
                "learner",
                game_id,
                position_id,
                "d7d5",
                "recent",
                proof_kind="discovery_mate",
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
                "d7d5",
                "recent",
                proof_kind="discovery_mate",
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
            client = app.test_client()
            query = {"reference": "recent", "alternative": "d7d5", "proof_kind": "discovery_mate"}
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
            assert page.data.count(b"Public discovered-mate example") == 2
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
                    "d7d5",
                    "recent",
                    proof_kind="discovery_mate",
                )
                assert stale["public_preparation"] is None
            finally:
                with prefix_path.open("r+b") as stream:
                    stream.write(saved[:1])
                prefix_path.chmod(0o400)
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before


def _skewer_index_workflow(tmp_path, monkeypatch):
    """Bind played and alternative royal-skewer witnesses to the public index."""
    import base64
    import contextlib
    import hashlib
    import random
    import sqlite3
    import subprocess
    import time

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_skewer_game as skewer_game
    import chess_coach.ops_opening_profile as profile_cli
    from chess_coach.fact_fingerprint import canonical, digest
    from chess_coach.objective_short_history import history_hash
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_profile_cli_db import private_database
    from chess_coach.opening_public_fork_later import bound
    from chess_coach.opening_public_proof_coverage import _selected
    from chess_coach.opening_public_proof_current import confirm
    from chess_coach.opening_public_proof_source import binding
    from chess_coach.opening_public_skewer import evaluate
    from chess_coach.opening_public_skewer_game import inspect
    from chess_coach.opening_public_skewer_policy import policy
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot
    from chess_coach.style_schedule_budget import history_budget

    lines = (
        "e4 e5 b3 d6 Bb2 d5 Bc3 Be7 Nf3 Bf6 a3 c5 g3 c4 b4 Ke7 b5 Qf8 exd5 h6 Bb4+ Kd7 Bxf8",
        "Nf3 d6 e4 e5 b3 d5 Bb2 Be7 Bc3 Bf6 a3 c5 g3 c4 b4 Ke7 b5 Qf8 exd5 h6 Bb4+ Kd7 Bxf8",
        "e4 e5 b3 d6 Bb2 d5 Bc3 Be7 Nf3 Bf6 a3 c5 g3 c4 b4 Ke7 b5 Qf8 exd5 h6 b6",
    )
    games = []
    for index, line in enumerate(lines):
        board = chess.Board()
        for san in line.split():
            board.push_san(san)
        assert len(board.move_stack) == (21 if index == 2 else 23)
        game = chess.pgn.Game.from_board(board)
        game.headers.update(
            Event="Rated Blitz game",
            White=f"Reference {index}-{1100 + index}",
            Black=f"Peer {index}-{1100 + index}",
            Result="1-0",
            Date="2026.10.01",
            TimeControl="600+0",
            WhiteElo="1700",
            BlackElo="1650",
        )
        games.append((game, [move.uci() for move in board.move_stack]))

    root = tmp_path / "public-skewer"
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
            White="learner",
            Black="synthetic peer",
            UTCDate="2026.01.02",
            UTCTime="12:06:00",
            TimeControl="600+0",
        )
        ingest_pgn(db, str(owned))
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        position_id = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=1", (game_id,)
        ).fetchone()[0]
        classify_game(db, game_id, version=VERSION, source_url=SOURCE)
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        owned.headers.update(White="Reference 0-1100", Black="Peer 0-1100")
        prior = (
            "e2e4 e7e5 f1c4 b8c6 d2d3 g8f6 b1c3 f8c5 g1f3 d7d6 "
            "h2h3 h7h6 a2a3 a7a6 b2b3 b7b6 c1b2 c8b7 f3h4 f6h7 "
            "a3a4 a6a5 b3b4 b6b5 g2g3 a8a7 h1g1 h8g8 d1h5 c6d4 h5f7"
        )
        prior_moves = prior.split()
        cycle = ["g1f3", "g8f6", "f3g1", "f6g8"]
        repeated_moves = prior_moves[:2] + cycle + prior_moves[2:4] + cycle + prior_moves[4:]
        repeated_board = chess.Board()
        for uci in repeated_moves:
            repeated_board.push_uci(uci)
        assert repeated_board.is_checkmate()
        repeated = chess.pgn.Game.from_board(repeated_board)
        repeated.headers.update(
            Event="Rated Blitz game",
            White="Reference 3-1103",
            Black="Peer 3-1103",
            Result="1-0",
            Date="2026.10.01",
            TimeControl="600+0",
            WhiteElo="1700",
            BlackElo="1650",
        )
        # Put the actual non-recorded witness first, so both presentations are
        # exercised through ordinary independent-game selection.
        text = "\n\n".join([str(games[2][0]), str(games[1][0]), str(games[0][0]), str(repeated)])
        noise = base64.b64encode(random.Random(793).randbytes(1_400_000)).decode()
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
                    "ETag": '"synthetic-skewer"',
                },
                content=prefix,
                request=request,
            )

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            acquire(root, "learner", client=client)
        assert build_recent(root, "learner")["accepted"] == 4
        assert build_history(root, "learner")["accepted"] == 4
        start = time.monotonic()
        deadline = start + 30
        with private_database(root, "learner", database=db_path) as read_db:
            version = read_db.connection.execute("PRAGMA data_version").fetchone()[0]
            with history_budget(deadline=deadline):
                base, index = binding(
                    read_db, root, "learner", game_id, position_id, "g1f3", deadline
                )
            full = bound(root, "learner", deadline)
            assert base["reference"]["license"] == "CC0-1.0"
            assert base["reference"]["source_sha256"] == hashlib.sha256(prefix).hexdigest()
            assert full[1] == hashlib.sha256(full[0][0].read_bytes()).hexdigest()
            selected = policy(base, full[1], "initial")
            result, _, _ = evaluate(full[0], selected, start, start + 20)
            confirm(
                read_db,
                root,
                "learner",
                game_id,
                position_id,
                "g1f3",
                deadline,
                base,
                index,
                full,
                version,
            )
        for label, (_, moves) in zip(("played", "alternative"), (games[2], games[1]), strict=True):
            branch = result[label]
            expected = 3 if label == "played" else 1
            assert branch["eligible"] == branch["selected"] == expected
            assert branch["supported"] == expected - int(label == "played")
            assert branch["unsupported"] == branch["censored"] == int(label == "played")
            assert branch["preparation_incomplete"] >= int(label == "played")
            example = branch["example"]
            assert example["ply"] == 21 and example["root_uci"] == "c3b4"
            assert example["proof"]["played"] == (label == "alternative")
            assert example["proof"]["root"] == "Bb4+"
            assert example["proof"]["target"] == "queen" and example["proof"]["square"] == "f8"
            assert example["proof"]["replies"] == 3
            board = chess.Board()
            for uci in moves[:20]:
                board.push_uci(uci)
            assert example["history_hash"] == history_hash(board)
            assert example["full_history_sha256"] == digest(canonical(moves))
            with sqlite3.connect(full[0][0].as_uri() + "?mode=ro&immutable=1", uri=True) as indexed:
                stored = indexed.execute(
                    "SELECT identity,moves FROM histories WHERE game_id=?", (example["record"],)
                ).fetchone()
            assert stored[0] == example["source_identity"]
            assert json.loads(stored[1]) == moves and example["record_hash"]
        selected_binding = {**selected, "index_sha256": full[1]}
        with sqlite3.connect(full[0][0].as_uri() + "?mode=ro&immutable=1", uri=True) as indexed:
            rows, _ = _selected(indexed, selected_binding, "e2e4", start + 20)
            played_row = next(
                row
                for row in rows
                if json.loads(
                    indexed.execute(
                        "SELECT moves FROM histories WHERE game_id=?", (row[0],)
                    ).fetchone()[0]
                )
                == games[0][1]
            )
            played = inspect(indexed, played_row, selected_binding, "e2e4", start, start + 20)
            played_identity = indexed.execute(
                "SELECT identity FROM histories WHERE game_id=?", (played_row[0],)
            ).fetchone()[0]
        assert played["example"]["record"] == played_row[0]
        assert played["example"]["source_identity"] == played_identity
        assert played["example"]["proof"]["played"] is True
        assert played["example"]["full_history_sha256"] == digest(canonical(games[0][1]))
        witness = result["played"]["example"]
        assert witness["ply"] == 21
        assert witness["recorded_uci"] == "b5b6" and witness["root_uci"] == "c3b4"
        assert witness["proof"]["played"] is False and witness["proof"]["replies"] == 3
        assert witness["proof"]["target"] == "queen" and witness["proof"]["square"] == "f8"
        assert witness["proof"]["reply"] == "Kd7" and witness["proof"]["capture"] == "Bxf8"
        variant = chess.Board()
        for uci in games[2][1][:20]:
            variant.push_uci(uci)
        assert witness["history_hash"] == history_hash(variant)
        assert witness["source_identity"] and witness["record_hash"]
        assert witness["full_history_sha256"] == digest(canonical(games[2][1]))
        assert result["played"]["preparation_incomplete"] >= 1
        continuation = policy(base, full[1], "continuation")
        later_start = time.monotonic()
        later, _, _ = evaluate(full[0], continuation, later_start, later_start + 20)
        for label, branch in later.items():
            expected = 2 if label == "played" else 1
            assert branch["status"] == "incomplete"
            assert branch["ended_before_window"] == expected
            assert branch["unsupported"] == int(label == "played")
            assert branch["preparation_incomplete"] == expected + int(label == "played")
            assert branch["censored"] == 0
            assert branch["example"] is None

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
            "g1f3",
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
                    "skewer",
                    "--fork-window",
                    window,
                ],
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            prepared = json.loads(output.getvalue())
            assert prepared["version"] == "public-opening-royal-skewer-v1"
            assert prepared["skewer_policy"]["window"] == window
            for label, branch in prepared["branches"].items():
                if window == "initial":
                    assert branch["supported"] == (2 if label == "played" else 1)
                    assert branch["unsupported"] == branch["censored"] == int(label == "played")
                    assert branch["example"]["proof"]["played"] == (label == "alternative")
                else:
                    assert branch["ended_before_window"] == (2 if label == "played" else 1)
                    assert branch["example"] is None
        patch.setattr(
            sys,
            "argv",
            [
                *args,
                "--prepare-public-forks",
                "--proof-kind",
                "skewer",
            ],
        )
        with pytest.raises(SystemExit, match="Opening profile unavailable"):
            profile_cli.main()

        def forbidden(*_args, **_kwargs):
            pytest.fail("proof, engine, provider, or learning on private read")

        with patch.context() as read:
            read.setattr(skewer_game, "inspect_proof", forbidden)
            read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
            read.setattr(httpx.Client, "send", forbidden)
            read.setattr(mastery, "update_mastery", forbidden)
            read.setattr(objective_worker, "process", forbidden)
            read.setattr(sys, "argv", [*args, "--proof-kind", "skewer"])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            shown = json.loads(output.getvalue())["public_preparation"]
            assert shown["skewer_status"] == "prepared"
            assert shown["branches"]["played"]["example"]["proof"]["played"] is False
            assert shown["branches"]["alternative"]["example"]["proof"]["played"] is True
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
            page = client.get(
                route,
                query_string={"reference": "recent", "alternative": "g1f3", "proof_kind": "skewer"},
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert page.status_code == 200
            assert b"Prepared public royal skewers" in page.data
            assert page.data.count(b"Public skewer example") == 2
            assert b"White is to move" in page.data and b"Bb4+" in page.data
            assert b"verified alternative" in page.data and b"was played" in page.data
            assert b"representative proof line" in page.data
            assert b"not necessarily the recorded continuation" in page.data
            prefix_path = planning / PREFIX_NAME
            original_prefix = prefix_path.read_bytes()
            artifacts = set(planning.glob("opening-public-proof-*.json"))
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
                    query_string={
                        "reference": "recent",
                        "alternative": "g1f3",
                        "proof_kind": "skewer",
                    },
                    base_url="https://coach.invalid",
                    headers={"Tailscale-User-Login": "fixture"},
                )
                assert stale.status_code == 200
                assert b"No current skewer preparation" in stale.data
                assert b"Public skewer example" not in stale.data
            finally:
                with prefix_path.open("r+b") as stream:
                    stream.write(original_prefix[:1])
                prefix_path.chmod(0o400)
            assert prefix_path.read_bytes() == original_prefix
            assert set(planning.glob("opening-public-proof-*.json")) == artifacts
        _skewer_prevention_workflow(
            root, db_path, args, planning, prefix_path, patch, full, base, games[0][1]
        )
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before
        print("skewer_index_gate=passed")


def _back_rank_index_workflow(tmp_path, monkeypatch):
    """Bind independently qualified back-rank mates through the public index."""
    import base64
    import contextlib
    import hashlib
    import random
    import sqlite3
    import subprocess
    import time

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_back_rank_game as back_game
    import chess_coach.opening_public_mate_example as mate_example
    import chess_coach.ops_opening_profile as profile_cli
    from chess_coach.fact_fingerprint import canonical, digest
    from chess_coach.objective_short_history import history_hash
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_profile_cli_db import private_database
    from chess_coach.opening_public_back_rank import evaluate
    from chess_coach.opening_public_back_rank_example import classify
    from chess_coach.opening_public_back_rank_policy import policy
    from chess_coach.opening_public_fork_later import bound
    from chess_coach.opening_public_proof_current import confirm
    from chess_coach.opening_public_proof_source import binding
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot
    from chess_coach.style_schedule_budget import history_budget

    tail = (
        "d4 Bg4 dxe5 Bxf3 Qxf3 dxe5 Bc4 Nf6 Qb3 Qe7 Nc3 c6 Bg5 b5 "
        "Nxb5 cxb5 Bxb5+ Nbd7 O-O-O Rd8 Rxd7 Rxd7 Rd1 Qe6 "
        "Bxd7+ Nxd7 Qb8+ Nxb8 Rd8#"
    )
    lines = (f"e4 e5 Nf3 d6 {tail}", f"Nf3 d6 e4 e5 {tail}")
    games = []
    for index, line in enumerate(lines):
        board = chess.Board()
        for san in line.split():
            board.push_san(san)
        assert board.is_checkmate() and len(board.move_stack) == 33
        game = chess.pgn.Game.from_board(board)
        game.headers.update(
            Event="Rated Blitz game",
            White=f"Reference {index}-{1100 + index}",
            Black=f"Peer {index}-{1100 + index}",
            Result="1-0",
            Date="2026.10.01",
            TimeControl="600+0",
            WhiteElo="1700",
            BlackElo="1650",
        )
        games.append((game, [move.uci() for move in board.move_stack]))

    generic = (
        "e2e4 e7e5 f1c4 b8c6 d2d3 g8f6 b1c3 f8c5 g1f3 d7d6 "
        "h2h3 h7h6 a2a3 a7a6 b2b3 b7b6 c1b2 c8b7 f3h4 f6h7 "
        "a3a4 a6a5 b3b4 b6b5 g2g3 a8a7 h1g1 h8g8 d1h5 c6d4 h5f7"
    )
    generic_board = chess.Board()
    for uci in generic.split():
        generic_board.push_uci(uci)
    assert generic_board.is_checkmate()
    generic_source = generic_board.copy(stack=True)
    generic_source.pop()
    qualified, other = classify(generic_source, time.monotonic() + 20)
    assert qualified == [] and other > 0
    generic_game = chess.pgn.Game.from_board(generic_board)
    generic_game.headers.update(
        Event="Rated Blitz game",
        White="Reference 2-1102",
        Black="Peer 2-1102",
        Result="1-0",
        Date="2026.10.01",
        TimeControl="600+0",
        WhiteElo="1700",
        BlackElo="1650",
    )

    root = tmp_path / "public-back-rank"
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
            White="learner",
            Black="synthetic peer",
            UTCDate="2026.01.02",
            UTCTime="12:06:00",
            TimeControl="600+0",
        )
        ingest_pgn(db, str(owned))
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        position_id = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=1", (game_id,)
        ).fetchone()[0]
        classify_game(db, game_id, version=VERSION, source_url=SOURCE)
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        owned.headers.update(White="Reference 0-1100", Black="Peer 0-1100")
        generic_moves = [move.uci() for move in generic_board.move_stack]
        cycle = ["g1f3", "g8f6", "f3g1", "f6g8"]
        repeated_moves = generic_moves[:2] + cycle + generic_moves[2:4] + cycle + generic_moves[4:]
        repeated_board = chess.Board()
        for uci in repeated_moves:
            repeated_board.push_uci(uci)
        assert repeated_board.is_checkmate()
        repeated = chess.pgn.Game.from_board(repeated_board)
        repeated.headers.update(
            Event="Rated Blitz game",
            White="Reference 3-1103",
            Black="Peer 3-1103",
            Result="1-0",
            Date="2026.10.01",
            TimeControl="600+0",
            WhiteElo="1700",
            BlackElo="1650",
        )
        text = "\n\n".join([*(str(game) for game, _ in games), str(generic_game), str(repeated)])
        noise = base64.b64encode(random.Random(1061).randbytes(1_400_000)).decode()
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
                    "ETag": '"synthetic-back-rank"',
                },
                content=prefix,
                request=request,
            )

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            acquire(root, "learner", client=client)
        assert build_recent(root, "learner")["accepted"] == 4
        assert build_history(root, "learner")["accepted"] == 4
        start = time.monotonic()
        deadline = start + 30
        with private_database(root, "learner", database=db_path) as read_db:
            version = read_db.connection.execute("PRAGMA data_version").fetchone()[0]
            with history_budget(deadline=deadline):
                base, index = binding(
                    read_db, root, "learner", game_id, position_id, "g1f3", deadline
                )
            full = bound(root, "learner", deadline)
            assert base["reference"]["license"] == "CC0-1.0"
            assert base["reference"]["source_sha256"] == hashlib.sha256(prefix).hexdigest()
            assert full[1] == hashlib.sha256(full[0][0].read_bytes()).hexdigest()
            selected = policy(base, full[1], "initial")
            result, _, _ = evaluate(full[0], selected, start, start + 20)
            confirm(
                read_db,
                root,
                "learner",
                game_id,
                position_id,
                "g1f3",
                deadline,
                base,
                index,
                full,
                version,
            )
        for label, (_, moves) in zip(("played", "alternative"), games, strict=True):
            branch = result[label]
            expected = 3 if label == "played" else 1
            assert branch["eligible"] == branch["selected"] == expected
            assert branch["analyzed"] == expected - int(label == "played")
            assert branch["supported"] == 1
            assert branch["other_mate_games"] == int(label == "played")
            assert branch["other_mates"] >= int(label == "played")
            assert branch["unsupported"] == branch["censored"] == int(label == "played")
            assert branch["preparation_incomplete"] == int(label == "played")
            example = branch["example"]
            assert example["ply"] == 33 and example["recorded_mate"]
            board = chess.Board()
            for uci in moves[: example["ply"] - 1]:
                board.push_uci(uci)
            assert example["side_to_move"] == ("white" if board.turn else "black")
            assert example["full_history_sha256"] == digest(canonical(moves))
            assert [item["move"] for item in example["alternatives"]] == ["d1d8"]
            for item in example["alternatives"]:
                assert item["status"] == "correct" and item["reason"] == "immediate_checkmate"
                assert item["history_hash"] == history_hash(board)
                assert item["geometry"]["king"] == "e8"
                assert item["geometry"]["checkers"] == ["d8"]
            with sqlite3.connect(full[0][0].as_uri() + "?mode=ro&immutable=1", uri=True) as indexed:
                stored = indexed.execute(
                    "SELECT identity,moves FROM histories WHERE game_id=?", (example["record"],)
                ).fetchone()
            assert stored[0] == example["source_identity"]
            assert json.loads(stored[1]) == moves and example["record_hash"]
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before
        continuation = policy(base, full[1], "continuation")
        later_start = time.monotonic()
        later, _, _ = evaluate(full[0], continuation, later_start, later_start + 20)
        for label, branch in later.items():
            expected = 2 if label == "played" else 1
            assert branch["status"] == "incomplete"
            assert branch["ended_before_window"] == expected
            assert branch["unsupported"] == int(label == "played")
            assert branch["preparation_incomplete"] == expected + int(label == "played")
            assert branch["censored"] == 0
            assert branch["example"] is None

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
            "g1f3",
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
                    "back_rank",
                    "--fork-window",
                    window,
                ],
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            prepared = json.loads(output.getvalue())
            assert prepared["version"] == "public-opening-back-rank-mate-v1"
            assert prepared["back_rank_policy"]["window"] == window
            for label, branch in prepared["branches"].items():
                if window == "initial":
                    assert branch["supported"] == 1
                    assert branch["unsupported"] == branch["censored"] == int(label == "played")
                else:
                    assert branch["ended_before_window"] == (2 if label == "played" else 1)
                    assert branch["example"] is None
        patch.setattr(
            sys,
            "argv",
            [
                *args,
                "--prepare-public-forks",
                "--proof-kind",
                "back_rank",
            ],
        )
        with pytest.raises(SystemExit, match="Opening profile unavailable"):
            profile_cli.main()

        def forbidden(*_args, **_kwargs):
            pytest.fail("proof, engine, provider, or learning on private read")

        with patch.context() as read:
            read.setattr(back_game, "classify", forbidden)
            read.setattr(mate_example, "judge", forbidden)
            read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
            read.setattr(httpx.Client, "send", forbidden)
            read.setattr(mastery, "update_mastery", forbidden)
            read.setattr(objective_worker, "process", forbidden)
            read.setattr(sys, "argv", [*args, "--proof-kind", "back_rank"])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            shown = json.loads(output.getvalue())["public_preparation"]
            assert shown["back_rank_status"] == "prepared"
            assert shown["branches"]["played"]["supported"] == 1
            assert shown["branches"]["alternative"]["supported"] == 1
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
            page = client.get(
                route,
                query_string={
                    "reference": "recent",
                    "alternative": "g1f3",
                    "proof_kind": "back_rank",
                },
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert page.status_code == 200
            assert b"Prepared public back-rank mates" in page.data
            assert page.data.count(b"Public back-rank example") == 2
            assert b"White is to move" in page.data and b"Rd8#" in page.data
            assert b"The defender has no legal reply" in page.data
            # Change and restore only this generated synthetic prefix, as in the
            # existing profile currentness workflow.
            prefix_path = planning / PREFIX_NAME
            original_prefix = prefix_path.read_bytes()
            artifacts = set(planning.glob("opening-public-proof-*.json"))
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
                    query_string={
                        "reference": "recent",
                        "alternative": "g1f3",
                        "proof_kind": "back_rank",
                    },
                    base_url="https://coach.invalid",
                    headers={"Tailscale-User-Login": "fixture"},
                )
                assert stale.status_code == 200
                assert b"No current back-rank preparation" in stale.data
                assert b"Public back-rank example" not in stale.data
            finally:
                with prefix_path.open("r+b") as stream:
                    stream.write(original_prefix[:1])
                prefix_path.chmod(0o400)
            assert prefix_path.read_bytes() == original_prefix
            assert set(planning.glob("opening-public-proof-*.json")) == artifacts
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before
        print("back_rank_index_gate=passed")


def _short_mate_index_workflow(tmp_path, monkeypatch):
    """Bind two genuine synthetic short mates through the immutable public index."""
    import base64
    import contextlib
    import hashlib
    import random
    import sqlite3
    import subprocess
    import time

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_short_mate_game as short_game
    import chess_coach.ops_opening_profile as profile_cli
    from chess_coach.fact_fingerprint import canonical, digest
    from chess_coach.objective_short_history import history_hash
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_profile_cli_db import private_database
    from chess_coach.opening_public_fork_later import bound
    from chess_coach.opening_public_proof_current import confirm
    from chess_coach.opening_public_proof_source import binding
    from chess_coach.opening_public_short_mate import evaluate
    from chess_coach.opening_public_short_mate_policy import policy
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot
    from chess_coach.style_schedule_budget import history_budget

    lines = (
        "e4 e5 Nf3 d6 Bc4 Bg4 Nc3 g6 Nxe5 Bxd1 Bxf7+ Ke7 Nd5#",
        "d4 e5 e4 d6 Bc4 Bg4 Nf3 g6 Nc3 a6 Nxe5 Bxd1 Bxf7+ Ke7 Nd5#",
    )
    games = []
    for index, line_text in enumerate(lines):
        board = chess.Board()
        for san in line_text.split():
            board.push_san(san)
        assert board.is_checkmate()
        game = chess.pgn.Game.from_board(board)
        game.headers.update(
            Event="Rated Blitz game",
            White=f"Reference {index}-{1100 + index}",
            Black=f"Peer {index}-{1100 + index}",
            Result="1-0",
            Date="2026.10.01",
            TimeControl="600+0",
            WhiteElo="1700",
            BlackElo="1650",
        )
        games.append((game, [move.uci() for move in board.move_stack]))

    root = tmp_path / "public-short-mate"
    planning = root / ".runtime" / "planning"
    data = root / ".runtime" / "data"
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
            White="learner",
            Black="synthetic peer",
            UTCDate="2026.01.02",
            UTCTime="12:06:00",
            TimeControl="600+0",
        )
        ingest_pgn(db, str(owned))
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        position_id = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=1", (game_id,)
        ).fetchone()[0]
        classify_game(db, game_id, version=VERSION, source_url=SOURCE)
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        owned.headers.update(White="Reference 0-1100", Black="Peer 0-1100")
        prior = [
            "e2e4",
            "e7e5",
            "f1c4",
            "b8c6",
            "d2d3",
            "g8f6",
            "b1c3",
            "f8c5",
            "g1f3",
            "d7d6",
            "h2h3",
            "h7h6",
            "a2a3",
            "a7a6",
            "b2b3",
            "b7b6",
            "c1b2",
            "c8b7",
            "f3h4",
            "f6h7",
            "a3a4",
            "a6a5",
            "b3b4",
            "b6b5",
            "g2g3",
            "a8a7",
            "h1g1",
            "h8g8",
            "d1h5",
            "c6d4",
            "h5f7",
        ]
        cycle = ["g1f3", "g8f6", "f3g1", "f6g8"]
        repeated_moves = prior[:2] + cycle + prior[2:4] + cycle + prior[4:]
        repeated_board = chess.Board()
        for uci in repeated_moves:
            repeated_board.push_uci(uci)
        assert repeated_board.is_checkmate()
        repeated = chess.pgn.Game.from_board(repeated_board)
        repeated.headers.update(
            Event="Rated Blitz game",
            White="Reference 2-1102",
            Black="Peer 2-1102",
            Result="1-0",
            Date="2026.10.01",
            TimeControl="600+0",
            WhiteElo="1700",
            BlackElo="1650",
        )
        text = "\n\n".join([*(str(game) for game, _ in games), str(repeated)])
        noise = base64.b64encode(random.Random(1060).randbytes(1_400_000)).decode()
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
                    "ETag": '"synthetic-short-mate"',
                },
                content=prefix,
                request=request,
            )

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            acquire(root, "learner", client=client)
        assert build_recent(root, "learner")["accepted"] == 3
        assert build_history(root, "learner")["accepted"] == 3
        start = time.monotonic()
        deadline = start + 30
        with private_database(root, "learner", database=db_path) as read_db:
            version = read_db.connection.execute("PRAGMA data_version").fetchone()[0]
            with history_budget(deadline=deadline):
                base, index = binding(
                    read_db, root, "learner", game_id, position_id, "d2d4", deadline
                )
            full = bound(root, "learner", deadline)
            assert base["reference"]["license"] == "CC0-1.0"
            assert base["reference"]["source_sha256"] == hashlib.sha256(prefix).hexdigest()
            assert full[1] == hashlib.sha256(full[0][0].read_bytes()).hexdigest()
            selected = policy(base, full[1], "initial")
            result, _, _ = evaluate(full[0], selected, start, start + 20)
            confirm(
                read_db,
                root,
                "learner",
                game_id,
                position_id,
                "d2d4",
                deadline,
                base,
                index,
                full,
                version,
            )
        for label, (_, moves) in zip(("played", "alternative"), games, strict=True):
            branch = result[label]
            expected = 2 if label == "played" else 1
            assert branch["eligible"] == branch["selected"] == expected
            assert branch["supported"] == branch["analyzed"] == 1
            assert branch["unsupported"] == branch["censored"] == expected - 1
            assert branch["preparation_incomplete"] >= expected - 1
            example = branch["example"]
            board = chess.Board()
            for uci in moves[: example["ply"] - 1]:
                board.push_uci(uci)
            assert example["side_to_move"] == ("white" if board.turn else "black")
            assert example["history_hash"] == history_hash(board)
            assert example["full_history_sha256"] == digest(canonical(moves))
            roots = example["alternatives"]
            assert {item["move"]["uci"] for item in roots} == {
                move.uci() for move in board.legal_moves
            }
            proved = [
                item for item in roots if item["status"] == "proved" and item["distance_plies"] == 3
            ]
            assert [item["move"]["uci"] for item in proved] == ["c4f7"]
            for item in proved:
                board.push_uci(item["move"]["uci"])
                assert {line["defense"]["uci"] for line in item["defenses"]} == {
                    move.uci() for move in board.legal_moves
                }
                for line in item["defenses"]:
                    board.push_uci(line["defense"]["uci"])
                    board.push_uci(line["mate"]["uci"])
                    assert board.is_checkmate()
                    board.pop()
                    board.pop()
                board.pop()
            with sqlite3.connect(full[0][0].as_uri() + "?mode=ro&immutable=1", uri=True) as indexed:
                stored = indexed.execute(
                    "SELECT identity,moves FROM histories WHERE game_id=?", (example["record"],)
                ).fetchone()
            assert stored[0] == example["source_identity"]
            assert json.loads(stored[1]) == moves
            assert example["record_hash"]
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before
        continuation = policy(base, full[1], "continuation")
        later_start = time.monotonic()
        later, _, _ = evaluate(full[0], continuation, later_start, later_start + 20)
        for label, branch in later.items():
            assert branch["status"] == "incomplete"
            assert branch["ended_before_window"] == 1
            assert branch["unsupported"] == int(label == "played")
            assert branch["preparation_incomplete"] == 1 + int(label == "played")
            assert branch["censored"] == 0
            assert branch["example"] is None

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
            "d2d4",
            "--reference",
            "recent",
        ]
        for window in ("continuation", "initial"):
            patch.setattr(
                sys,
                "argv",
                [*args, "--prepare-public", "--proof-kind", "short_mate", "--fork-window", window],
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            prepared = json.loads(output.getvalue())
            assert prepared["version"] == "public-opening-short-mate-v1"
            assert prepared["short_mate_policy"]["window"] == window
            for label, branch in prepared["branches"].items():
                if window == "initial":
                    assert branch["supported"] == 1
                    assert branch["unsupported"] == branch["censored"] == int(label == "played")
                else:
                    assert branch["ended_before_window"] == 1 and branch["example"] is None
        patch.setattr(
            sys,
            "argv",
            [*args, "--prepare-public-forks", "--proof-kind", "short_mate"],
        )
        with pytest.raises(SystemExit, match="Opening profile unavailable"):
            profile_cli.main()

        def forbidden(*_args, **_kwargs):
            pytest.fail("proof, engine, provider, or learning on private read")

        with patch.context() as read:
            read.setattr(short_game, "proof", forbidden)
            read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
            read.setattr(httpx.Client, "send", forbidden)
            read.setattr(mastery, "update_mastery", forbidden)
            read.setattr(objective_worker, "process", forbidden)
            read.setattr(sys, "argv", [*args, "--proof-kind", "short_mate"])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            shown = json.loads(output.getvalue())["public_preparation"]
            assert shown["short_mate_status"] == "prepared"
            assert shown["branches"]["played"]["supported"] == 1
            assert shown["branches"]["alternative"]["supported"] == 1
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
            page = client.get(
                route,
                query_string={
                    "reference": "recent",
                    "alternative": "d2d4",
                    "proof_kind": "short_mate",
                },
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert page.status_code == 200
            assert b"Prepared public short forced mates" in page.data
            assert page.data.count(b"Public short-mate example") == 2
            assert b"White is to move" in page.data
            assert b"Defender reply" in page.data and b"mating answer" in page.data
            assert b"Bxf7+" in page.data and b"Nd5#" in page.data
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before
        print("short_mate_index_gate=passed")


def _immediate_mate_index_workflow(tmp_path, monkeypatch):
    """Exercise real indexed mate preparation with isolated synthetic data."""
    import base64
    import contextlib
    import hashlib
    import random
    import sqlite3
    import subprocess
    import time

    import httpx
    import pytest

    import chess_coach.opening_public_mate_example as mate_example_module
    import chess_coach.opening_public_mate_game as mate_game_module
    import chess_coach.ops_opening_profile as mate_cli_main
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_profile_cli_report import report as mate_cli_report
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot

    real_connect = sqlite3.connect
    # Qualify original indexed mate records for both real branch selections.
    with monkeypatch.context() as mate_cli:
        mate_cli.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        from chess_coach.fact_fingerprint import canonical, digest
        from chess_coach.objective_short_history import (
            history_hash as mate_history_hash,
        )
        from chess_coach.opening_full_history_build import build as build_mate_history
        from chess_coach.opening_profile_cli_db import private_database as mate_database
        from chess_coach.opening_public_fork_later import bound as mate_bound
        from chess_coach.opening_public_mate import evaluate as evaluate_mate
        from chess_coach.opening_public_mate_policy import policy as mate_policy
        from chess_coach.opening_public_proof_current import confirm as confirm_mate
        from chess_coach.opening_public_proof_source import binding as mate_binding
        from chess_coach.style_schedule_budget import (
            history_budget as mate_history_budget,
        )

        mate_root = tmp_path / "public-mate"
        mate_planning = mate_root / ".runtime" / "planning"
        mate_data = mate_root / ".runtime" / "data"
        mate_planning.mkdir(parents=True, mode=0o700)
        mate_data.mkdir(mode=0o700)
        mate_db_path = mate_data / "synthetic.sqlite"
        mate_histories = (
            "e2e4 e7e5 f1c4 b8c6 d2d3 g8f6 b1c3 f8c5 g1f3 d7d6 "
            "h2h3 h7h6 a2a3 a7a6 b2b3 b7b6 c1b2 c8b7 f3h4 f6h7 "
            "a3a4 a6a5 b3b4 b6b5 g2g3 a8a7 h1g1 h8g8 d1h5 c6d4 h5f7",
            "d2d4 e7e5 e2e4 b8c6 f1c4 g8f6 b1c3 f8c5 g1f3 d7d6 "
            "h2h3 h7h6 a2a3 a7a6 b2b3 b7b6 c1b2 c8b7 f3h4 f6h7 "
            "a3a4 a6a5 b3b4 b6b5 g2g3 a8a7 h1g1 h8g8 d1h5 c6d4 h5f7",
        )

        def mate_reference(mate_index, mate_history):
            mate_board = chess.Board()
            for mate_uci in mate_history.split():
                mate_board.push_uci(mate_uci)
            assert mate_board.is_checkmate() == (not mate_history.endswith("h5g5"))
            mate_pgn = chess.pgn.Game.from_board(mate_board)
            mate_pgn.headers.update(
                Event="Rated Blitz game",
                White=f"Reference {mate_index}-{1100 + mate_index}",
                Black=f"Peer {mate_index}-{1100 + mate_index}",
                Result="1-0",
                Date="2026.10.01",
                TimeControl="600+0",
                WhiteElo="1700",
                BlackElo="1650",
            )
            return str(mate_pgn)

        with mate_cli.context() as mate_setup:
            mate_setup.setattr(sqlite3, "connect", real_connect)
            mate_db = Database(mate_db_path)
            mate_db.initialize()
            import_snapshot(mate_db)
            mate_pgn = chess.pgn.Game()
            mate_pgn.headers.update(
                White="learner",
                Black="synthetic peer",
                Result="1-0",
                UTCDate="2026.01.02",
                UTCTime="12:06:00",
                TimeControl="600+0",
            )
            mate_board, mate_node = mate_pgn.board(), mate_pgn
            for mate_uci in mate_histories[0].split():
                mate_move = mate_board.parse_uci(mate_uci)
                mate_node = mate_node.add_variation(mate_move)
                mate_board.push(mate_move)
            ingest_pgn(mate_db, str(mate_pgn))
            mate_game = mate_db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
            mate_position = mate_db.connection.execute(
                "SELECT id FROM positions WHERE game_id=? AND ply=1", (mate_game,)
            ).fetchone()[0]
            classify_game(mate_db, mate_game, version=VERSION, source_url=SOURCE)
            mate_pgn.headers["White"] = "synthetic peer"
            mate_pgn.headers["Black"] = "learner"
            mate_pgn.headers["UTCDate"] = "2026.01.03"
            ingest_pgn(mate_db, str(mate_pgn))
            mate_black_game = mate_db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
            mate_black_position = mate_db.connection.execute(
                "SELECT id FROM positions WHERE game_id=? AND ply=2", (mate_black_game,)
            ).fetchone()[0]
            classify_game(mate_db, mate_black_game, version=VERSION, source_url=SOURCE)
            mate_db.close()
        mate_db_hash = hashlib.sha256(mate_db_path.read_bytes()).hexdigest()
        mate_moves = mate_histories[0].split()
        mate_cycle = ["g1f3", "g8f6", "f3g1", "f6g8"]
        mate_repeated = " ".join(
            mate_moves[:2] + mate_cycle + mate_moves[2:4] + mate_cycle + mate_moves[4:]
        )
        mate_repetition_board = chess.Board()
        for mate_uci in mate_repeated.split()[:6]:
            mate_repetition_board.push_uci(mate_uci)
        assert mate_repetition_board.is_repetition(2)
        # The extra alternative-branch game declines a legal major-piece mate.
        mate_unplayed = " ".join([*mate_histories[1].split()[:-1], "h5g5"])
        mate_text = "\n\n".join(
            mate_reference(mate_index, mate_history)
            for mate_index, mate_history in enumerate(
                (mate_histories[0], mate_unplayed, mate_histories[1], mate_repeated)
            )
        )
        noise = base64.b64encode(random.Random(743).randbytes(1_400_000)).decode()
        mate_zstd = subprocess.run(
            ["/usr/bin/zstd", "-q", "-c"],
            input=(mate_text + "\n\n{" + noise).encode(),
            stdout=subprocess.PIPE,
            check=True,
        ).stdout
        assert len(mate_zstd) > PREFIX_BYTES
        mate_prefix = mate_zstd[:PREFIX_BYTES]

        def mate_response(request):
            return httpx.Response(
                206,
                headers={
                    "Content-Range": f"bytes 0-{PREFIX_BYTES - 1}/{PREFIX_BYTES * 2}",
                    "Content-Length": str(PREFIX_BYTES),
                    "ETag": '"synthetic-immediate-mate"',
                },
                content=mate_prefix,
                request=request,
            )

        with httpx.Client(transport=httpx.MockTransport(mate_response)) as mate_fake:
            acquire(mate_root, "learner", client=mate_fake)
        assert build_recent(mate_root, "learner")["accepted"] == 4
        assert build_mate_history(mate_root, "learner")["accepted"] == 4
        mate_cli.setenv("CHESS_SUBJECT", "learner")
        mate_cli.setenv("CHESS_DB", str(mate_db_path))
        mate_cli.setattr(
            sys,
            "argv",
            [
                "opening-profile",
                "--project-root",
                str(mate_root),
                "--game-id",
                str(mate_game),
                "--position-id",
                str(mate_position),
                "--alternative",
                "d2d4",
                "--reference",
                "recent",
                "--prepare-public-forks",
                "--proof-kind",
                "mate",
            ],
        )
        with pytest.raises(SystemExit, match="Opening profile unavailable"):
            mate_cli_main.main()
        for mate_window in ("initial", "continuation"):
            mate_start = time.monotonic()
            mate_deadline = mate_start + 30
            with mate_database(mate_root, "learner") as mate_read_db:
                mate_version = mate_read_db.connection.execute("PRAGMA data_version").fetchone()[0]
                with mate_history_budget(deadline=mate_deadline):
                    mate_base, mate_index = mate_binding(
                        mate_read_db,
                        mate_root,
                        "learner",
                        mate_game,
                        mate_position,
                        "d2d4",
                        mate_deadline,
                    )
                mate_full = mate_bound(mate_root, "learner", mate_deadline)
                assert mate_base["reference"]["license"] == "CC0-1.0"
                assert (
                    mate_base["reference"]["source_sha256"]
                    == hashlib.sha256(mate_prefix).hexdigest()
                )
                assert mate_full[1] == hashlib.sha256(mate_full[0][0].read_bytes()).hexdigest()
                mate_selected = mate_policy(mate_base, mate_full[1], mate_window)
                mate_result, _, _ = evaluate_mate(
                    mate_full[0], mate_selected, mate_start, mate_start + 20
                )
                confirm_mate(
                    mate_read_db,
                    mate_root,
                    "learner",
                    mate_game,
                    mate_position,
                    "d2d4",
                    mate_deadline,
                    mate_base,
                    mate_index,
                    mate_full,
                    mate_version,
                )
            mate_cli.setattr(
                sys,
                "argv",
                [
                    "opening-profile",
                    "--project-root",
                    str(mate_root),
                    "--game-id",
                    str(mate_game),
                    "--position-id",
                    str(mate_position),
                    "--alternative",
                    "d2d4",
                    "--reference",
                    "recent",
                    "--prepare-public",
                    "--proof-kind",
                    "mate",
                    "--fork-window",
                    mate_window,
                ],
            )
            mate_output = io.StringIO()
            with contextlib.redirect_stdout(mate_output):
                mate_cli_main.main()
            mate_prepared = json.loads(mate_output.getvalue())
            assert mate_prepared["version"] == "public-opening-immediate-mate-v1"
            assert mate_prepared["mate_policy"]["window"] == mate_window
            assert mate_prepared["branches"] == mate_result
            for mate_label, mate_history in zip(
                ("played", "alternative"), (mate_histories[0], mate_unplayed), strict=True
            ):
                mate_branch = mate_result[mate_label]
                mate_expected = 2
                assert mate_branch["eligible"] == mate_branch["selected"] == mate_expected
                if mate_window == "continuation":
                    assert mate_branch["status"] == "incomplete"
                    assert mate_branch["ended_before_window"] == (
                        1 if mate_label == "played" else 2
                    )
                    assert mate_branch["unsupported"] == (1 if mate_label == "played" else 0)
                    assert mate_branch["censored"] == 0
                    assert mate_branch["preparation_incomplete"] == mate_expected
                    assert mate_branch["example"] is None
                    continue
                assert (
                    mate_branch["analyzed"]
                    == mate_branch["supported"]
                    == (1 if mate_label == "played" else 2)
                )
                assert mate_branch["unsupported"] == (1 if mate_label == "played" else 0)
                assert mate_branch["censored"] == (1 if mate_label == "played" else 0)
                assert mate_branch["preparation_incomplete"] == (1 if mate_label == "played" else 0)
                mate_example = mate_branch["example"]
                assert mate_example["ply"] == 31
                assert mate_example["recorded_mate"] == (mate_label == "played")
                assert [item["move"] for item in mate_example["alternatives"]] == ["h5f7"]
                assert mate_example["alternatives"][0]["reason"] == "immediate_checkmate"
                mate_source_board = chess.Board()
                for mate_uci in mate_history.split()[:-1]:
                    mate_source_board.push_uci(mate_uci)
                assert mate_example["alternatives"][0]["history_hash"] == mate_history_hash(
                    mate_source_board
                )
                assert mate_example["full_history_sha256"] == digest(
                    canonical(mate_history.split())
                )
                mate_indexed = real_connect(
                    mate_full[0][0].as_uri() + "?mode=ro&immutable=1", uri=True
                )
                mate_stored = mate_indexed.execute(
                    "SELECT h.identity,h.moves,g.context FROM histories h "
                    "JOIN games g ON g.id=h.game_id WHERE h.game_id=?",
                    (mate_example["record"],),
                ).fetchone()
                mate_indexed.close()
                assert mate_stored[0] == mate_example["source_identity"]
                assert json.loads(mate_stored[1]) == mate_history.split()
                assert json.loads(mate_stored[2])["Result"] == "1-0"
                assert mate_example["record_hash"]
        # Major-piece tasks reuse the same original histories and proof store.
        from chess_coach.opening_public_major_mate import evaluate as evaluate_major
        from chess_coach.opening_public_major_mate_policy import policy as major_policy

        major_start = time.monotonic()
        major_selected = major_policy(mate_base, mate_full[1], "initial")
        major_result, _, _ = evaluate_major(
            mate_full[0], major_selected, major_start, major_start + 20
        )
        # If an empty mate scan crosses the proof deadline, the source-bound
        # branch remains incomplete instead of becoming a negative result.
        from types import SimpleNamespace

        import chess_coach.opening_public_major_mate_example as major_example_module
        import chess_coach.opening_public_mate as mate_collector

        crossed = {"value": False}
        cutoff = time.monotonic() + 20

        def deadline_clock():
            return cutoff + 1 if crossed["value"] else cutoff - 1

        def empty_after_deadline(_board):
            crossed["value"] = True
            return []

        def deadline_check(deadline):
            if deadline_clock() >= deadline:
                raise TimeoutError("fixture proof deadline")

        with mate_cli.context() as major_timeout:
            major_timeout.setattr(major_example_module, "immediate_mates", empty_after_deadline)
            major_timeout.setattr(major_example_module, "check", deadline_check)
            major_timeout.setattr(mate_collector, "time", SimpleNamespace(monotonic=deadline_clock))
            expired, _, _ = evaluate_major(mate_full[0], major_selected, cutoff - 1, cutoff)
        assert crossed["value"]
        assert expired["played"]["interrupted"] is True
        assert expired["played"]["analyzed"] == 0
        assert expired["played"]["preparation_incomplete"] == expired["played"]["selected"]
        assert expired["played"]["example"] is None

        major_played = major_result["played"]
        major_other = major_result["alternative"]
        assert major_played["supported"] == 1 and major_played["applicable"] == 1
        major_line = major_played["example"]["recorded_line"]
        assert 1 < major_line["plies"] <= 36
        assert len(major_line["san"]) == major_line["plies"]
        assert major_other["supported"] == 2 and major_other["applicable"] == 2
        major_example = major_other["example"]
        assert major_example["recorded_line"] is None and not major_example["recorded_mate"]
        assert "h5f7" in {answer["move"] for answer in major_example["alternatives"]}
        mate_cli.setattr(
            sys,
            "argv",
            [
                "opening-profile",
                "--project-root",
                str(mate_root),
                "--game-id",
                str(mate_game),
                "--position-id",
                str(mate_position),
                "--alternative",
                "d2d4",
                "--reference",
                "recent",
                "--prepare-public",
                "--proof-kind",
                "major_mate",
            ],
        )
        major_output = io.StringIO()
        with contextlib.redirect_stdout(major_output):
            mate_cli_main.main()
        major_prepared = json.loads(major_output.getvalue())
        assert major_prepared["version"] == "public-opening-major-piece-mate-v1"
        assert major_prepared["branches"] == major_result

        # A real black-owned selection must analyze the same game
        # even though its final mate was delivered by the other side.
        mate_black_start = time.monotonic()
        mate_black_deadline = mate_black_start + 30
        with mate_database(mate_root, "learner") as mate_read_db:
            mate_black_version = mate_read_db.connection.execute("PRAGMA data_version").fetchone()[
                0
            ]
            with mate_history_budget(deadline=mate_black_deadline):
                mate_black_base, mate_black_index = mate_binding(
                    mate_read_db,
                    mate_root,
                    "learner",
                    mate_black_game,
                    mate_black_position,
                    "c7c5",
                    mate_black_deadline,
                )
            mate_black_full = mate_bound(mate_root, "learner", mate_black_deadline)
            mate_black_policy = mate_policy(mate_black_base, mate_black_full[1], "initial")
            mate_black_result, _, _ = evaluate_mate(
                mate_black_full[0],
                mate_black_policy,
                mate_black_start,
                mate_black_start + 20,
            )
            confirm_mate(
                mate_read_db,
                mate_root,
                "learner",
                mate_black_game,
                mate_black_position,
                "c7c5",
                mate_black_deadline,
                mate_black_base,
                mate_black_index,
                mate_black_full,
                mate_black_version,
            )
        assert mate_black_base["color"] == "black"
        mate_black_played = mate_black_result["played"]
        assert mate_black_played["eligible"] == mate_black_played["selected"] == 2
        assert mate_black_played["analyzed"] == 1
        assert mate_black_played["unsupported"] == 1
        assert mate_black_played["censored"] == 1
        assert mate_black_played["preparation_incomplete"] == 1

        def mate_forbidden(*_args, **_kwargs):
            pytest.fail("proof, engine, or provider on private read")

        with mate_cli.context() as mate_read:
            mate_read.setattr(mate_game_module, "immediate_mates", mate_forbidden)
            mate_read.setattr(mate_example_module, "judge", mate_forbidden)
            mate_read.setattr(chess.engine.SimpleEngine, "popen_uci", mate_forbidden)
            mate_read.setattr(httpx.Client, "send", mate_forbidden)
            mate_shown = mate_cli_report(
                mate_root,
                "learner",
                mate_game,
                mate_position,
                "d2d4",
                "recent",
                proof_kind="mate",
            )["public_preparation"]
            assert mate_shown["mate_status"] == "prepared"
            assert mate_shown["branches"]["played"]["supported"] == 1
            assert mate_shown["branches"]["alternative"]["supported"] == 2
            mate_read.setattr(
                sys,
                "argv",
                [
                    "opening-profile",
                    "--project-root",
                    str(mate_root),
                    "--game-id",
                    str(mate_game),
                    "--position-id",
                    str(mate_position),
                    "--alternative",
                    "d2d4",
                    "--reference",
                    "recent",
                    "--proof-kind",
                    "mate",
                ],
            )
            mate_output = io.StringIO()
            with contextlib.redirect_stdout(mate_output):
                mate_cli_main.main()
            assert json.loads(mate_output.getvalue())["public_preparation"] == mate_shown
            mate_app = create_app(
                db_path=mate_db_path,
                project_root=mate_root,
                subject="learner",
                actor="fixture",
                corpus="test",
                login="fixture",
                origin="https://coach.invalid",
            )
            mate_route = f"/repertoire/games/{mate_game}/openings/{mate_position}/profile"
            mate_client = mate_app.test_client()
            assert mate_client.get(mate_route, base_url="https://coach.invalid").status_code == 403
            mate_page = mate_client.get(
                mate_route,
                query_string={"reference": "recent", "alternative": "d2d4", "proof_kind": "mate"},
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert mate_page.status_code == 200
            assert b"Prepared public immediate mates" in mate_page.data
            assert mate_page.data.count(b"Public mate example") == 2
        with mate_cli.context() as major_read:
            import chess_coach.opening_public_major_mate_game as major_game_module

            major_read.setattr(major_game_module, "immediate", mate_forbidden)
            major_read.setattr(major_game_module, "recorded", mate_forbidden)
            major_read.setattr(chess.engine.SimpleEngine, "popen_uci", mate_forbidden)
            major_read.setattr(httpx.Client, "send", mate_forbidden)
            major_shown = mate_cli_report(
                mate_root,
                "learner",
                mate_game,
                mate_position,
                "d2d4",
                "recent",
                proof_kind="major_mate",
            )["public_preparation"]
            assert major_shown["branches"] == major_result
            major_read.setattr(
                sys,
                "argv",
                [
                    "opening-profile",
                    "--project-root",
                    str(mate_root),
                    "--game-id",
                    str(mate_game),
                    "--position-id",
                    str(mate_position),
                    "--alternative",
                    "d2d4",
                    "--reference",
                    "recent",
                    "--proof-kind",
                    "major_mate",
                ],
            )
            major_output = io.StringIO()
            with contextlib.redirect_stdout(major_output):
                mate_cli_main.main()
            assert json.loads(major_output.getvalue())["public_preparation"] == major_shown
            major_page = mate_client.get(
                mate_route,
                query_string={
                    "reference": "recent",
                    "alternative": "d2d4",
                    "proof_kind": "major_mate",
                },
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert major_page.status_code == 200
            assert b"Prepared public major-piece mates" in major_page.data
            assert major_page.data.count(b"Public example") == 2
            assert b"not a forced conversion" in major_page.data
            missing_page = mate_client.get(
                mate_route,
                query_string={
                    "reference": "recent",
                    "alternative": "d2d4",
                    "proof_kind": "major_mate",
                    "fork_window": "continuation",
                },
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert b"No current major-piece mate preparation" in missing_page.data
            major_index = mate_full[0][0]
            major_original = major_index.read_bytes()
            major_mode = major_index.stat().st_mode & 0o777
            try:
                major_index.chmod(major_mode | 0o200)
                major_index.write_bytes(major_original + b"changed")
                major_index.chmod(major_mode)
                stale = mate_cli_report(
                    mate_root,
                    "learner",
                    mate_game,
                    mate_position,
                    "d2d4",
                    "recent",
                    proof_kind="major_mate",
                )["public_preparation"]
                assert stale is None
            finally:
                major_index.chmod(major_mode | 0o200)
                major_index.write_bytes(major_original)
                major_index.chmod(major_mode)
            assert (
                hashlib.sha256(major_index.read_bytes()).digest()
                == hashlib.sha256(major_original).digest()
            )
        assert hashlib.sha256(mate_db_path.read_bytes()).hexdigest() == mate_db_hash
        print("synthetic indexed immediate mate: both branches and unavailable window")


def _mate_defense_index_workflow(tmp_path, monkeypatch):
    """Prepare and read both origins from fixed, separate public histories."""
    import base64
    import contextlib
    import hashlib
    import random
    import subprocess
    import time

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_created_backrank_example as verifier
    import chess_coach.opening_public_mate_defense_scan as defense_game
    import chess_coach.ops_opening_profile as cli
    from chess_coach.fact_fingerprint import canonical, digest
    from chess_coach.objective_short_history import history_hash
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_profile_cli_report import report
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot

    histories = (
        "f3 e5 a3 a6 g3 b6 g4 Qh4#",
        "f3 Nc6 g4 e5 h3 a6 a3 Qh4#",
        "a3 e5 f3 a6 g3 b6 g4 Qh4#",
        "a3 Nc6 f3 a6 g4 e5 h3 h6 b3 Qh4#",
    )

    resource_histories = (
        "Nf3 a5 g3 a4 Bg2 Ra6 O-O Ra7 Nh4 Na6 f3 d5 d3 d4 Nd2 c5 "
        "Nb1 Qa5 Nd2 b5 Nb1 Qb6 Nd2 Qb7 Nb1 Qa8 Nd2 Kd7 Nb1 Kc6 Nd2 Kb7 f4+",
        "g3 a5 Nf3 a4 Bg2 Ra6 O-O Ra7 Nh4 Na6 f3 d5 d3 d4 Nd2 c5 "
        "Nb1 Qa5 Nd2 b5 Nb1 Qb6 Nd2 Qb7 Nb1 Qa8 Nd2 Kd7 Nb1 Kc6 Nd2 Kb7 f4+",
    )

    def resource_game(text, white, black):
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
            WhiteElo="1700",
            BlackElo="1650",
        )
        return value

    def game(text, white, black):
        board = chess.Board()
        for san in text.split():
            board.push_san(san)
        assert board.is_checkmate()
        value = chess.pgn.Game.from_board(board)
        value.headers.update(
            Event="Rated Blitz game",
            White=white,
            Black=black,
            Result="0-1",
            Date="2026.10.01",
            UTCDate="2026.10.01",
            UTCTime="12:06:00",
            TimeControl="600+0",
            WhiteElo="1700",
            BlackElo="1650",
        )
        return value

    expired = defense_game.scan(
        None,
        None,
        None,
        None,
        [],
        [],
        [(1, chess.Board(), chess.Move.from_uci("e2e4"))],
        False,
        time.monotonic() - 2,
        time.monotonic() - 1,
    )
    assert expired["analyzed"] == expired["nominated"] == 0
    assert expired["positions_unvisited"] == 1 and expired["preparation_incomplete"] == 1

    root = tmp_path / "public-mate-defense"
    planning, data = root / ".runtime" / "planning", root / ".runtime" / "data"
    planning.mkdir(parents=True, mode=0o700)
    data.mkdir(mode=0o700)
    db_path = data / "synthetic.sqlite"
    with monkeypatch.context() as patch:
        patch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        db = Database(db_path)
        db.initialize()
        import_snapshot(db)
        ingest_pgn(db, str(game(histories[0], "learner", "synthetic peer")))
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        position_id = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=1", (game_id,)
        ).fetchone()[0]
        classify_game(db, game_id, version=VERSION, source_url=SOURCE)
        ingest_pgn(db, str(resource_game(resource_histories[0], "learner", "synthetic peer")))
        resource_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        resource_position = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=1", (resource_id,)
        ).fetchone()[0]
        classify_game(db, resource_id, version=VERSION, source_url=SOURCE)
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        public = [
            str(game(history, f"Reference {number}", f"Peer {number}"))
            for number, history in enumerate(histories)
        ]
        public.extend(
            str(resource_game(history, f"Resource {number}", f"Peer {number}"))
            for number, history in enumerate(resource_histories)
        )
        # The repeated record is collapsed; the distinct faster-control record is excluded.
        skewed = game(histories[0], "Skewed reference", "Skewed peer")
        skewed.headers["TimeControl"] = "60+0"
        public.extend((public[0], str(skewed)))
        noise = base64.b64encode(random.Random(801).randbytes(1_400_000)).decode()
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
                    "ETag": '"synthetic-mate-defense"',
                },
                content=prefix,
                request=request,
            )

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            acquire(root, "learner", client=client)
        recent_result = build_recent(root, "learner")
        assert recent_result["accepted"] == 7 and recent_result["duplicates"] >= 1
        assert build_history(root, "learner")["accepted"] == 7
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
            "a2a3",
            "--reference",
            "recent",
            "--proof-kind",
            "mate_defense",
        ]
        assert (
            report(
                root, "learner", game_id, position_id, "a2a3", "recent", proof_kind="mate_defense"
            )["public_preparation"]
            is None
        )
        patch.setattr(sys, "argv", [*args, "--prepare-public"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.main()
        prepared = json.loads(output.getvalue())
        assert prepared["version"] == "public-opening-immediate-mate-defense-v1"
        assert prepared["reference"]["license"] == "CC0-1.0"
        assert prepared["reference"]["source_sha256"] == hashlib.sha256(prefix).hexdigest()
        for label, indexes in (("played", (0, 1)), ("alternative", (2, 3))):
            branch = prepared["branches"][label]
            assert branch["eligible"] == branch["selected"] == 2
            assert branch["status"] in {"prepared", "incomplete"}
            assert {value["observer"]["origin"] for value in branch["examples"]} == {
                "newly_allowed",
                "anchored_preexisting",
            }
            for value in branch["examples"]:
                origin = value["observer"]["origin"]
                source_index = indexes[0 if origin == "newly_allowed" else 1]
                expected = game(histories[source_index], "Reference", "Peer")
                moves = [move.uci() for move in expected.mainline_moves()]
                board = chess.Board()
                for uci in moves[: value["ply"] - 1]:
                    board.push_uci(uci)
                assert board.ep_square is None
                assert value["history_hash"] == history_hash(board)
                assert value["full_history_sha256"] == digest(canonical(moves))
                assert value["recorded_uci"] == moves[value["ply"] - 1]
                if origin == "anchored_preexisting":
                    anchor = value["observer"]["anchors"][0]
                    move = board.parse_uci(anchor["alternative"]["uci"])
                    assert move.uci() != value["recorded_uci"]
                    assert not board.is_capture(move) and not board.gives_check(move)
                    assert not move.promotion
                    anchored = board.copy(stack=True)
                    anchored.push(move)
                    anchored.push_uci(value["witness"]["uci"])
                    assert anchored.is_checkmate()
                board.push_uci(value["recorded_uci"])
                board.push_uci(value["witness"]["uci"])
                assert board.is_checkmate()
                assert value["witness"]["uci"] == "d8h4"
                assert value["recorded_verdict"]["reason"] == "opponent_immediate_checkmate"
                assert any(
                    item["move"] == "e2e3" and item["reason"] == "no_immediate_checkmate_reply"
                    for item in value["alternatives"]
                )
                assert value["history_sha256"] and value["full_history_sha256"]
                assert value["source_identity"] and value["record_hash"]

        # The same qualified source supplies shelter/mate and stationary-resource examples.
        shelter_args = [*args[:-1], "king_shelter"]
        assert (
            report(
                root, "learner", game_id, position_id, "a2a3", "recent", proof_kind="king_shelter"
            )["public_preparation"]
            is None
        )
        patch.setattr(sys, "argv", [*shelter_args, "--prepare-public"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.main()
        shelter = json.loads(output.getvalue())
        from chess_coach.king_safety_geometry import change as shelter_change
        from chess_coach.king_safety_geometry import shelter as shelter_view

        def selected_board(item, texts, factory):
            matches = []
            for text in texts:
                source_game = factory(text, "Reference", "Peer")
                moves = [move.uci() for move in source_game.mainline_moves()]
                if digest(canonical(moves)) == item["full_history_sha256"]:
                    matches.append(moves)
            assert len(matches) == 1
            moves = matches[0]
            source_board = chess.Board()
            for uci in moves[: item["ply"] - 1]:
                source_board.push_uci(uci)
            assert item["history_hash"] == history_hash(source_board)
            recorded = source_board.parse_uci(moves[item["ply"] - 1])
            assert item["recorded_san"] == source_board.san(recorded)
            return source_board, recorded

        for label, indexes in (("played", (0, 1)), ("alternative", (2, 3))):
            item = shelter["branches"][label]["example"]
            assert item is not None
            source_board, recorded = selected_board(
                item, [histories[index] for index in indexes], game
            )
            source_before = source_board.fen(), tuple(source_board.move_stack)
            evidence = item["certificate"]
            assert evidence["kind"] == "immediate_mate_contrast"
            assert evidence["recorded"]["move"] == recorded.uci()
            assert evidence["recorded"]["reason"] == "opponent_immediate_checkmate"
            alternate = source_board.parse_uci(evidence["alternative"]["move"])
            assert source_board.piece_type_at(alternate.from_square) == chess.PAWN
            assert (
                chess.square_name(alternate.from_square)
                in shelter_view(source_board, source_board.turn)["zone"]
            )
            geometry = shelter_change(source_board, alternate)
            assert geometry == (evidence["before"], evidence["after"])
            assert evidence["alternative"]["reason"] == "no_immediate_checkmate_reply"
            mating = evidence["recorded"]["mate_reply"]["uci"]
            assert mating == evidence["conditional_check"]["uci"] == "d8h4"
            lost_board = source_board.copy(stack=True)
            lost_board.push(recorded)
            lost_board.push_uci(mating)
            assert lost_board.is_checkmate()
            safe_board = source_board.copy(stack=True)
            safe_board.push(alternate)
            replies = list(safe_board.legal_moves)
            assert {move.uci() for move in replies} == set(evidence["alternative"]["legal_replies"])
            for move in replies:
                examined = safe_board.copy(stack=True)
                examined.push(move)
                assert not examined.is_checkmate()
            checking = safe_board.parse_uci(mating)
            assert safe_board.gives_check(checking)
            safe_board.push(checking)
            king_replies = {
                safe_board.san(move)
                for move in safe_board.legal_moves
                if safe_board.piece_type_at(move.from_square) == chess.KING
            }
            assert king_replies
            assert king_replies == set(evidence["conditional_check"]["king_replies"])
            assert (source_board.fen(), tuple(source_board.move_stack)) == source_before

        resource_args = [
            "opening-profile",
            "--project-root",
            str(root),
            "--game-id",
            str(resource_id),
            "--position-id",
            str(resource_position),
            "--alternative",
            "g2g3",
            "--reference",
            "recent",
            "--proof-kind",
            "king_shelter",
        ]
        patch.setattr(sys, "argv", [*resource_args, "--prepare-public"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.main()
        resources = json.loads(output.getvalue())
        from chess_coach.king_shelter_stationary import assess, verify

        for label, index in (("played", 0), ("alternative", 1)):
            item = resources["branches"][label]["example"]
            assert item is not None
            source_board, recorded = selected_board(
                item, [resource_histories[index]], resource_game
            )
            source_before = source_board.fen(), tuple(source_board.move_stack)
            evidence = item["certificate"]
            assert evidence["kind"] == "stationary_resource"
            proof = evidence["certificate"]
            root_move = source_board.parse_uci(proof["root"])
            assert proof["root"] == "f3f4" and proof["checker"] == "g2"
            assert evidence["root"] == source_board.san(root_move)
            assert item["recorded_san"] == source_board.san(recorded)
            assert proof["rear"] == "a8" and proof["rear_piece"] == "q"
            assert proof["before"]["king"] == proof["after"]["king"] == "g1"
            assert "f3" in proof["before"]["pawns"] and "f3" not in proof["after"]["pawns"]
            assert shelter_change(source_board, root_move) == (proof["before"], proof["after"])
            assert source_board.piece_at(chess.G2) == chess.Piece(chess.BISHOP, chess.WHITE)
            after_root = source_board.copy(stack=True)
            after_root.push(root_move)
            assert after_root.piece_at(chess.G2) == source_board.piece_at(chess.G2)
            assert set(after_root.checkers()) == {chess.G2}
            assert proof["king"] == chess.square_name(after_root.king(after_root.turn))
            assert {reply["move"] for reply in proof["replies"]} == {
                move.uci() for move in after_root.legal_moves
            }
            assert proof["replies"]
            for reply in proof["replies"]:
                continuation = after_root.copy(stack=True)
                evasion = continuation.parse_uci(reply["move"])
                assert continuation.san(evasion) == reply["san"]
                continuation.push(evasion)
                capture = continuation.parse_uci(reply["capture"])
                assert capture.uci() == "g2a8" and continuation.san(capture) == reply["capture_san"]
                assert reply["net"] >= 6
            fresh = assess(source_board, root_move, lambda: None)
            assert fresh is not None and json.loads(json.dumps(fresh)) == proof
            assert (source_board.fen(), tuple(source_board.move_stack)) == source_before

        board = chess.Board()
        for san in resource_histories[0].split()[:-1]:
            board.push_san(san)
        fen, stack = board.fen(), tuple(board.move_stack)
        root_move = board.parse_san("f4+")
        proof = assess(board, root_move, lambda: None)
        assert proof is not None and verify(board, root_move, proof, lambda: None)
        assert not verify(board, root_move, None, lambda: None)
        assert board.fen() == fen and tuple(board.move_stack) == stack

        # Fixed full-history counterplay control: h3/e3 replace one knight out-and-back.
        counterplay_history = (
            "Nf3 a5 g3 a4 Bg2 Ra6 O-O Ra7 Nh4 Na6 f3 d5 d3 d4 "
            "h3 c5 e3 Qa5 Nd2 b5 Nb1 Qb6 Nd2 Qb7 Nb1 Qa8 "
            "Nd2 Kd7 Nb1 Kc6 Nd2 Kb7"
        )
        counterplay = chess.Board()
        for san in counterplay_history.split():
            counterplay.push_san(san)
        rejected_move = counterplay.parse_san("f4+")
        counterplay_after = counterplay.copy(stack=True)
        counterplay_after.push(rejected_move)
        assert set(counterplay_after.checkers()) == {chess.G2}
        off_target = set()
        for reply in counterplay_after.legal_moves:
            continuation = counterplay_after.copy(stack=True)
            continuation.push(reply)
            capture = chess.Move.from_uci("g2a8")
            if capture not in continuation.legal_moves:
                continue
            continuation.push(capture)
            off_target.update(
                move.uci() for move in continuation.legal_moves if continuation.is_capture(move)
            )
        assert off_target & {"c8h3", "d4e3"}
        import chess_coach.skewer_game_consequence as consequence

        counterplay_state = counterplay.fen(), tuple(counterplay.move_stack)
        reasons = []
        original_counterplay = consequence.counterplay_reason

        def observed_counterplay(*args, **kwargs):
            value = original_counterplay(*args, **kwargs)
            reasons.append(value)
            return value

        with patch.context() as guarded:
            guarded.setattr(consequence, "counterplay_reason", observed_counterplay)
            assert assess(counterplay, rejected_move, lambda: None) is None
        assert "other_capture_unresolved" in reasons
        assert (counterplay.fen(), tuple(counterplay.move_stack)) == counterplay_state

        # Castling and a later luft move remain legal nominations from actual source history.
        from chess_coach.opening_public_shelter_budget import Budget as ShelterBudget
        from chess_coach.opening_public_shelter_roots import roots as shelter_roots

        castle_board = chess.Board()
        source_sans = resource_histories[0].split()
        for san in source_sans[:6]:
            castle_board.push_san(san)
        castle = castle_board.parse_san("O-O")
        assert castle in list(
            shelter_roots(castle_board, castle, ShelterBudget(time.monotonic() + 10))
        )
        castle_geometry = shelter_change(castle_board, castle)
        assert castle_geometry[0]["king"] == "e1" and castle_geometry[1]["king"] == "g1"
        castle_board.push(castle)
        castle_board.push_san("Ra7")
        luft = castle_board.parse_san("h3")
        assert luft in list(shelter_roots(castle_board, luft, ShelterBudget(time.monotonic() + 10)))
        luft_before, luft_after = shelter_change(castle_board, luft)
        assert "h2" in luft_before["pawns"] and "h3" in luft_after["pawns"]

        from chess_coach.opening_public_shelter_scan import scan as shelter_scan

        untouched = shelter_scan(
            [(1, board, root_move)], {}, "invented", [], [], time.monotonic() - 1
        )
        assert untouched["checked"] == 0 and untouched["unvisited"] == 2
        assert untouched["incomplete"] and untouched["example"] is None
        with patch.context() as late:
            late.setattr(
                "chess_coach.opening_public_shelter_scan_pass.resource",
                lambda *_args: {"kind": "stationary_resource", "root": "f4+", "certificate": proof},
            )

            def stop_later(*_args):
                raise TimeoutError("invented late boundary")

            late.setattr("chess_coach.opening_public_shelter_scan_pass.contrast", stop_later)
            partial = shelter_scan(
                [(1, board, root_move)],
                {"source": "https://example.invalid", "record": 1, "record_hash": "synthetic"},
                "invented",
                [root_move.uci()],
                [],
                time.monotonic() + 10,
            )
            assert (
                partial["incomplete"] and partial["example"]["certificate"]["certificate"] == proof
            )
            assert partial["unvisited"] == 0 and partial["entered"]

        from chess_coach.style_projection import prepare as prepare_owned_projection

        owned_projection = prepare_owned_projection(root, "learner")
        assert len(owned_projection["profile"]["dimensions"]) == 19
        integrated_args = [
            "opening-profile",
            "--project-root",
            str(root),
            "--game-id",
            str(game_id),
            "--position-id",
            str(position_id),
            "--alternative",
            "a2a3",
            "--reference",
            "recent",
            "--integrated",
        ]
        patch.setattr(sys, "argv", integrated_args)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.main()
        integrated = json.loads(output.getvalue())
        assert integrated["version"] == "integrated-opening-profile-v1"
        assert integrated["owned"]["status"] == "prepared"
        assert integrated["owned"]["dimensions"] == owned_projection["profile"]["dimensions"]
        assert integrated["owned"]["dimensions"]["protect_guard"]["direction"] is None
        assert integrated["owned"]["dimensions"]["protect_guard"]["trend"] is None
        assert integrated["decision"]["played"] == "f2f3"
        assert integrated["decision"]["candidate"] == "a2a3"
        assert integrated["public"]["played"]["matched_candidates"] == 2
        assert integrated["public"]["played"]["excluded_context"] >= 1
        assert integrated["public"]["candidate"]["matched_candidates"] == 2
        assert integrated["decision"]["history_fingerprint"]
        rows = {(row["family"], row["window"]): row for row in integrated["families"]}
        assert len(rows) == 49
        for family in ("mate_defense", "king_shelter"):
            selected_family = rows[family, "initial"]
            assert selected_family["status"] == "prepared"
            assert selected_family["played"]["example_available"]
            assert selected_family["candidate"]["example_available"]
            assert selected_family["played"]["selected"] == 2
            assert selected_family["candidate"]["selected"] == 2
        mate_example = rows["mate_defense", "initial"]["played"]["examples"][0]
        assert mate_example["observer"]["origin"] in {"newly_allowed", "anchored_preexisting"}
        assert mate_example["recorded_verdict"]["reason"] == "opponent_immediate_checkmate"
        shelter_example = rows["king_shelter", "initial"]["played"]["examples"][0]
        assert shelter_example["certificate"]["kind"] == "immediate_mate_contrast"
        assert (
            shelter_example["certificate"]["recorded"]["reason"] == "opponent_immediate_checkmate"
        )
        assert shelter_example["source"] and shelter_example["ply"]
        assert rows["king_shelter", "continuation"]["status"] == "unavailable"
        assert rows["pawn_endgame", "terminal"]["status"] == "unavailable"
        assert len(output.getvalue().encode()) <= 131072
        assert '"pgn":' not in output.getvalue() and '"fen":' not in output.getvalue()
        assert "synthetic peer" not in output.getvalue()

        # Both independently replayed branches transpose after four plies; they remain
        # distinct source histories and contribute at most once per branch game.
        transposed = []
        for history in resource_histories:
            board = chess.Board()
            for san in history.split()[:4]:
                board.push_san(san)
            transposed.append(board)
        assert transposed[0].fen() == transposed[1].fen()
        assert tuple(transposed[0].move_stack) != tuple(transposed[1].move_stack)
        resource_integrated_args = [
            "opening-profile",
            "--project-root",
            str(root),
            "--game-id",
            str(resource_id),
            "--position-id",
            str(resource_position),
            "--alternative",
            "g2g3",
            "--reference",
            "recent",
            "--integrated",
        ]
        patch.setattr(sys, "argv", resource_integrated_args)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.main()
        integrated_resource = json.loads(output.getvalue())
        resource_rows = {
            (row["family"], row["window"]): row for row in integrated_resource["families"]
        }
        selected_resource = resource_rows["king_shelter", "initial"]
        assert selected_resource["played"]["example_available"]
        assert selected_resource["candidate"]["example_available"]
        assert (
            selected_resource["played"]["selected"]
            == selected_resource["candidate"]["selected"]
            == 1
        )
        assert (
            resources["branches"]["played"]["example"]["full_history_sha256"]
            != (resources["branches"]["alternative"]["example"]["full_history_sha256"])
        )

        def forbidden(*_args, **_kwargs):
            pytest.fail("proof, engine, or provider on private read")

        with patch.context() as read:
            read.setattr(defense_game, "observe", forbidden)
            read.setattr(verifier, "judge", forbidden)
            read.setattr("chess_coach.opening_public_proof_evaluate.shelter_evaluate", forbidden)
            read.setattr("chess_coach.opening_public_shelter_resource.assess", forbidden)
            read.setattr("chess_coach.opening_public_shelter_resource.verify", forbidden)
            read.setattr("chess_coach.opening_public_shelter_mate.observe", forbidden)
            read.setattr("chess_coach.opening_public_shelter_mate_verify.judge", forbidden)
            read.setattr("chess_coach.opening_public_proof_evaluate.evaluate", forbidden)
            read.setattr("chess_coach.style_report.style_report", forbidden)
            read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
            read.setattr(httpx.Client, "send", forbidden)
            read.setattr(mastery, "update_mastery", forbidden)
            read.setattr(objective_worker, "process", forbidden)
            shown = report(
                root, "learner", game_id, position_id, "a2a3", "recent", proof_kind="mate_defense"
            )["public_preparation"]
            assert shown["branches"] == prepared["branches"]
            read.setattr(sys, "argv", args)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cli.main()
            assert json.loads(output.getvalue())["public_preparation"] == shown
            assert (
                report(
                    root,
                    "learner",
                    resource_id,
                    resource_position,
                    "g2g3",
                    "recent",
                    proof_kind="king_shelter",
                )["public_preparation"]["branches"]
                == resources["branches"]
            )
            read.setattr(sys, "argv", resource_args)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cli.main()
            assert (
                json.loads(output.getvalue())["public_preparation"]["branches"]
                == resources["branches"]
            )
            read.setattr(sys, "argv", integrated_args)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cli.main()
            assert json.loads(output.getvalue()) == integrated

            # A late serialization boundary cannot return an otherwise valid aggregate.
            import chess_coach.opening_integrated_cli as integrated_cli
            import chess_coach.opening_integrated_public_session as integrated_session

            original_render = integrated_cli._render

            def render_then_expire(value):
                text = original_render(value)

                def expired(_deadline):
                    raise TimeoutError("synthetic post-render expiry")

                late.setattr(integrated_session, "check", expired)
                return text

            with read.context() as late:
                late.setattr(integrated_cli, "_render", render_then_expire)
                output = io.StringIO()
                with contextlib.redirect_stdout(output), pytest.raises(SystemExit):
                    cli.main()
                assert output.getvalue() == ""
            read.setattr(sys, "argv", integrated_args)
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
            page = client.get(
                route,
                base_url="https://coach.invalid",
                query_string={
                    "reference": "recent",
                    "alternative": "a2a3",
                    "proof_kind": "mate_defense",
                },
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert page.status_code == 200
            assert "no-store" in page.headers["Cache-Control"]
            assert b"newly allowed" in page.data and b"anchored preexisting" in page.data
            shelter_route = f"/repertoire/games/{resource_id}/openings/{resource_position}/profile"
            page = client.get(
                shelter_route,
                base_url="https://coach.invalid",
                query_string={
                    "reference": "recent",
                    "alternative": "g2g3",
                    "proof_kind": "king_shelter",
                },
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert page.status_code == 200 and "no-store" in page.headers["Cache-Control"]
            assert (
                b"stationary checking piece" in page.data and b"overall compensation" in page.data
            )
            integrated_page = client.get(
                route,
                base_url="https://coach.invalid",
                query_string={
                    "reference": "recent",
                    "alternative": "a2a3",
                    "comparison": "integrated",
                },
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert integrated_page.status_code == 200
            assert "no-store" in integrated_page.headers["Cache-Control"]
            assert b"Integrated opening comparison" in integrated_page.data
            assert (
                b"mate defense" in integrated_page.data and b"king shelter" in integrated_page.data
            )
            assert len(integrated_page.data) <= 131072
            assert b"eligible opportunities" in integrated_page.data.lower()
            assert b"Center and named structures" in integrated_page.data
            assert b"Queen states and legal check responses" in integrated_page.data
            assert b"/style-choices/prepared" in integrated_page.data
            assert b"history_sha256" not in integrated_page.data
            assert b"synthetic peer" not in integrated_page.data
            prefix_path = planning / PREFIX_NAME
            original = prefix_path.read_bytes()

            # Change only this invented source prefix after encoding; final checks refuse it.
            def render_then_change_prefix(value):
                text = original_render(value)
                prefix_path.chmod(0o600)
                with prefix_path.open("r+b") as stream:
                    stream.write(bytes([original[0] ^ 1]))
                return text

            try:
                with read.context() as racing:
                    racing.setattr(integrated_cli, "_render", render_then_change_prefix)
                    read.setattr(sys, "argv", integrated_args)
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output), pytest.raises(SystemExit):
                        cli.main()
                    assert output.getvalue() == ""
            finally:
                prefix_path.chmod(0o600)
                with prefix_path.open("r+b") as stream:
                    stream.write(original[:1])
                prefix_path.chmod(0o400)

            prefix_path.chmod(0o600)
            try:
                with prefix_path.open("r+b") as stream:
                    stream.write(bytes([original[0] ^ 1]))
                stale = client.get(
                    route,
                    base_url="https://coach.invalid",
                    query_string={
                        "reference": "recent",
                        "alternative": "a2a3",
                        "proof_kind": "mate_defense",
                    },
                    headers={"Tailscale-User-Login": "fixture"},
                )
                assert stale.status_code == 200
                assert b"No current immediate-mate defense preparation" in stale.data
                stale_integrated = client.get(
                    route,
                    base_url="https://coach.invalid",
                    query_string={
                        "reference": "recent",
                        "alternative": "a2a3",
                        "comparison": "integrated",
                    },
                    headers={"Tailscale-User-Login": "fixture"},
                )
                assert stale_integrated.status_code == 503
                assert (
                    report(
                        root,
                        "learner",
                        resource_id,
                        resource_position,
                        "g2g3",
                        "recent",
                        proof_kind="king_shelter",
                    )["public_preparation"]
                    is None
                )
            finally:
                with prefix_path.open("r+b") as stream:
                    stream.write(original[:1])
                prefix_path.chmod(0o400)
            missing = report(
                root,
                "learner",
                game_id,
                position_id,
                "a2a3",
                "recent",
                fork_window="continuation",
                proof_kind="mate_defense",
            )
            assert missing["public_preparation"] is None
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before


def _forcing_response_index_workflow(tmp_path, monkeypatch):
    """Exercise source-bound composed and check-only responses in both branches."""
    import base64
    import contextlib
    import hashlib
    import random
    import sqlite3
    import subprocess
    import time

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_forcing_cell as forcing_cell
    import chess_coach.opening_public_forcing_guard as forcing_guard
    import chess_coach.opening_public_forcing_matrix as forcing_matrix
    import chess_coach.opening_public_forcing_scan as forcing_game
    from chess_coach.fact_fingerprint import canonical, digest
    from chess_coach.objective_short_history import history_hash
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_profile_cli_db import private_database
    from chess_coach.opening_profile_cli_report import report
    from chess_coach.opening_public_forcing import branch as forcing_branch
    from chess_coach.opening_public_forcing_policy import policy as forcing_policy
    from chess_coach.opening_public_forcing_result import composed
    from chess_coach.opening_public_fork_later import bound
    from chess_coach.opening_public_proof_source import binding
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot
    from chess_coach.ops_opening_profile import main as profile_cli
    from chess_coach.style_schedule_budget import BudgetExceeded

    histories = (
        "Nf3 e5 Nxe5 d6 f3 a6 g3 b6 g4",
        "a3 e5 Nf3 a6 Nxe5 d6 f3 b6 g3 a5 g4",
        "Nf3 e5 Nxe5 Nc6 Nc3 a6 d3 b6 f3 h6 g3 a5 f4 Nxe5 fxe5",
        "Nf3 a6 Ng1 a5 d3 e6 a3 Ke7 h3 Kf6 Bg5+ Kxg5 a4 Bb4+ Qd2+",
        "a3 a6 d3 e6 b3 Ke7 h3 Kf6 Bg5+ Kxg5 a4 Bb4+ Qd2+",
        "e4 d5 exd5 Qxd5 Nc3 Qa5 Bb5+ Kd8",
        "e4 e5 Nf3 d6 Bb5+ Ke7",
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
            Result="0-1",
            Date="2026.10.01",
            UTCDate="2026.10.01",
            UTCTime="12:06:00",
            TimeControl="600+0",
            WhiteElo="1700",
            BlackElo="1650",
        )
        return board, value

    root = tmp_path / "public-forcing-response"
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
        for number, color, ply, alternative in ((0, "white", 1, "a2a3"), (5, "black", 2, "e7e5")):
            _, owned = game(
                histories[number],
                "learner" if color == "white" else "synthetic peer",
                "learner" if color == "black" else "synthetic peer",
            )
            ingest_pgn(db, str(owned))
            game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
            position_id = db.connection.execute(
                "SELECT id FROM positions WHERE game_id=? AND ply=?", (game_id, ply)
            ).fetchone()[0]
            classify_game(db, game_id, version=VERSION, source_url=SOURCE)
            decisions.append((game_id, position_id, alternative))
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        public = [
            str(game(history, f"Reference {number}", f"Peer {number}")[1])
            for number, history in enumerate(histories)
        ]
        noise = base64.b64encode(random.Random(805).randbytes(1_400_000)).decode()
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
                    "ETag": '"synthetic-forcing-response"',
                },
                content=prefix,
                request=request,
            )

        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            acquire(root, "learner", client=client)
        assert build_recent(root, "learner")["accepted"] == len(histories)
        assert build_history(root, "learner")["accepted"] == len(histories)
        patch.setenv("CHESS_DB", str(db_path))
        patch.setenv("CHESS_SUBJECT", "learner")

        # Simulate the proof deadline expiring after one real checked response.
        # The index refuses further SQL at that point, so earlier attribution
        # must already have been fetched for the partial result to survive.
        started = time.monotonic()
        with private_database(root, "learner", database=db_path) as read_db:
            base, _ = binding(read_db, root, "learner", *decisions[0], started + 30)
        full = bound(root, "learner", started + 30)
        identity = forcing_policy(base, full[1], "initial")
        source_binding = {**identity, "index_sha256": full[1]}
        original_judge = forcing_matrix.judge
        stopped = {"value": False}
        with sqlite3.connect(full[0][0].as_uri() + "?mode=ro&immutable=1", uri=True) as index:

            def expire_after_checked(row, board, target, *arguments):
                original_judge(row, board, target, *arguments)
                if target is not None:
                    stopped["value"] = True
                    index.set_progress_handler(lambda: 1, 1)
                    raise TimeoutError("fixture deadline after checked response")

            with patch.context() as interrupted:
                interrupted.setattr(forcing_matrix, "judge", expire_after_checked)
                partial = forcing_branch(
                    index,
                    source_binding,
                    source_binding["source"]["played"],
                    started + 20,
                    start=started,
                )
        assert stopped["value"] and partial["interrupted"]
        assert partial["preparation_incomplete"] >= 1
        partial_context = partial["contexts"][partial["single"]]
        partial_matrix = partial_context["matrix"]
        assert partial_context["source"] and partial_context["record_hash"]
        assert partial_matrix["interrupted"] and partial_matrix["unvisited"] > 0
        assert partial_matrix["rows"][0]["mate"]["reason"] != "unvisited"
        assert partial_matrix["rows"][0]["protection"]["reason"] != "unvisited"
        assert partial_context["composed"] is None

        early = chess.Board()
        for san in histories[0].split()[:4]:
            early.push_san(san)
        started = time.monotonic()
        early_matrix = forcing_matrix.evaluate(
            early, early.parse_uci("f2f3"), started, started + 20
        )
        assert not early_matrix["interrupted"] and composed(early, early_matrix) is None
        for text in histories[:2]:
            board, _ = game(text, "Reference", "Peer")
            board.pop()
            started = time.monotonic()
            matrix = forcing_matrix.evaluate(board, board.parse_uci("g3g4"), started, started + 20)
            assert not matrix["interrupted"]
            proof = composed(board, matrix)
            roots = {row["uci"]: row for row in matrix["rows"]}
            assert proof is not None and proof["unsafe_uci"] == "g3g4"
            assert roots["e5d3"]["protection"]["reason"] == "no_profitable_immediate_capture"
            assert roots["e5d3"]["mate"]["reason"] == "no_immediate_checkmate_reply"
            assert roots["g3g4"]["mate"]["reason"] == "opponent_immediate_checkmate"

        guard_board, _ = game(histories[2], "Reference", "Peer")
        for _ in range(3):
            guard_board.pop()
        started = time.monotonic()
        guard_matrix = forcing_matrix.evaluate(
            guard_board, guard_board.parse_uci("f3f4"), started, started + 20
        )
        guard_rows = {row["uci"]: row for row in guard_matrix["rows"]}
        assert guard_rows["f3f4"]["guard"]["guard_witness"]["recapture"] == "f4e5"
        assert guard_rows["d3d4"]["guard"]["status"] == "unknown"

        def guard_budget_exhausted(*_args, **_kwargs):
            raise BudgetExceeded("fixture guard node limit")

        with patch.context() as exhausted:
            exhausted.setattr(forcing_guard, "assess", guard_budget_exhausted)
            started = time.monotonic()
            limited = forcing_matrix.evaluate(
                guard_board, guard_board.parse_uci("f3f4"), started, started + 20
            )
        assert limited["guard_incomplete"]
        assert any(row["guard"].get("reason") == "guard_node_limit" for row in limited["rows"])

        # A bounded guard failure is incomplete work, not a negative finding.
        hit = {"value": False}

        def stop_after_guard(row, board, target, *arguments):
            if hit["value"]:
                raise TimeoutError("fixture deadline after guard limit")
            original_judge(row, board, target, *arguments)
            hit["value"] = row["guard"].get("reason") == "guard_node_limit"

        with (
            sqlite3.connect(full[0][0].as_uri() + "?mode=ro&immutable=1", uri=True) as index,
            patch.context() as exhausted,
        ):
            exhausted.setattr(forcing_guard, "assess", guard_budget_exhausted)
            exhausted.setattr(forcing_matrix, "judge", stop_after_guard)
            started = time.monotonic()
            limited_branch = forcing_branch(
                index,
                source_binding,
                source_binding["source"]["played"],
                started + 20,
                start=started,
            )
        assert hit["value"] and limited_branch["preparation_incomplete"] >= 1
        assert any(
            row["guard"].get("reason") == "guard_node_limit"
            for context in limited_branch["contexts"].values()
            for row in context["matrix"]["rows"]
        )

        for actor, (game_id, position_id, alternative) in enumerate(decisions):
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
                "forcing_response",
            ]
            assert (
                report(
                    root,
                    "learner",
                    game_id,
                    position_id,
                    alternative,
                    "recent",
                    proof_kind="forcing_response",
                )["public_preparation"]
                is None
            )
            patch.setattr(sys, "argv", [*args, "--prepare-public"])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli()
            prepared = json.loads(output.getvalue())
            assert prepared["version"] == "public-opening-forcing-response-v1"
            assert prepared["reference"]["license"] == "CC0-1.0"
            assert prepared["reference"]["source_sha256"] == hashlib.sha256(prefix).hexdigest()
            for label, branch in prepared["branches"].items():
                assert branch["eligible"] and branch["selected"]
                assert branch["selected"] <= 10
                if actor == 0:
                    assert branch["example"] is not None
                    value = branch["contexts"][branch["example"]]
                    roots = {row["uci"]: row for row in value["matrix"]["rows"]}
                    proof = value["composed"]
                    assert proof["safe_uci"] != proof["unsafe_uci"]
                    assert (
                        roots[proof["safe_uci"]]["protection"]["reason"]
                        == "no_profitable_immediate_capture"
                    )
                    assert (
                        roots[proof["safe_uci"]]["mate"]["reason"] == "no_immediate_checkmate_reply"
                    )
                    assert (
                        roots[proof["unsafe_uci"]]["mate"]["reason"]
                        == "opponent_immediate_checkmate"
                    )
                    assert len(roots) <= 9 and proof["origin"] == "unknown"
                    from chess_coach.opening_integrated_forcing import contexts as compact_contexts

                    compact = compact_contexts(branch)
                    linked = compact["contexts"][compact["example"]]
                    assert linked["source"] == value["source"] and linked["ply"] == value["ply"]
                    assert linked["history_hash"] == value["history_hash"]
                    assert linked["origin"] == proof["origin"]
                    assert "matrix" not in linked
                    assert {row["uci"] for row in linked["rows"]} == set(roots)
                    safe_row = next(
                        row for row in linked["rows"] if row["uci"] == proof["safe_uci"]
                    )
                    assert safe_row["san"] == roots[proof["safe_uci"]]["san"]
                    assert safe_row["mate"]["reason"] == "no_immediate_checkmate_reply"
                    assert safe_row["protection"]["reason"] == "no_profitable_immediate_capture"
                    candidates = (0, 2, 3) if label == "played" else (1, 4)
                    originals = [
                        game(histories[index], "Reference", "Peer")[0] for index in candidates
                    ]
                    source_moves = [
                        [move.uci() for move in original.move_stack] for original in originals
                    ]
                    moves = next(
                        item
                        for item in source_moves
                        if digest(canonical(item)) == value["full_history_sha256"]
                    )
                    source = chess.Board()
                    for uci in moves[: value["ply"] - 1]:
                        source.push_uci(uci)
                    assert value["history_hash"] == history_hash(source)
                    assert value["recorded_uci"] == moves[value["ply"] - 1]
            if actor == 0:
                played = prepared["branches"]["played"]
                guard = played["categories"]["guard"]
                guarded = played["contexts"][guard["context"]]
                guarded_rows = {row["uci"]: row for row in guarded["matrix"]["rows"]}
                retained_guard = guarded_rows[guard["uci"]]["guard"]
                assert retained_guard["status"] == "supported"
                assert retained_guard["guard_witness"] is not None
                for branch in prepared["branches"].values():
                    item = branch["categories"]["countercheck"]
                    context = branch["contexts"][item["context"]]
                    row = next(
                        row for row in context["matrix"]["rows"] if row["uci"] == item["uci"]
                    )
                    assert item["uci"] == "d1d2"
                    assert row["evasion"]["interposition"] and row["evasion"]["countercheck"]
                    assert row["protection"]["status"] == "unresolved"
            else:
                played = prepared["branches"]["played"]
                assert played["categories"]["capture"]["uci"] == "a5b5"
                assert played["categories"]["block"]["uci"] == "b8c6"
                assert played["categories"]["king_evasion"]["uci"] == "e8d8"
                assert (
                    prepared["branches"]["alternative"]["categories"]["king_evasion"]["uci"]
                    == "e8e7"
                )

            def forbidden(*_args, **_kwargs):
                pytest.fail("proof, engine, provider, or learning on private read")

            with patch.context() as read:
                read.setattr(forcing_game, "evaluate", forbidden)
                read.setattr(forcing_cell, "mate_judge", forbidden)
                read.setattr(forcing_cell, "protection_judge", forbidden)
                read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
                read.setattr(httpx.Client, "send", forbidden)
                read.setattr(mastery, "update_mastery", forbidden)
                read.setattr(objective_worker, "process", forbidden)
                shown = report(
                    root,
                    "learner",
                    game_id,
                    position_id,
                    alternative,
                    "recent",
                    proof_kind="forcing_response",
                )["public_preparation"]
                assert shown["branches"] == prepared["branches"]
                read.setattr(sys, "argv", args)
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    profile_cli()
                assert json.loads(output.getvalue())["public_preparation"] == shown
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
                    "alternative": alternative,
                    "proof_kind": "forcing_response",
                }
                page = client.get(
                    route,
                    query_string=query,
                    base_url="https://coach.invalid",
                    headers={"Tailscale-User-Login": "fixture"},
                )
                assert page.status_code == 200 and "no-store" in page.headers["Cache-Control"]
                assert b"Prepared public forcing responses" in page.data
                missing = report(
                    root,
                    "learner",
                    game_id,
                    position_id,
                    alternative,
                    "recent",
                    fork_window="continuation",
                    proof_kind="forcing_response",
                )
                assert missing["public_preparation"] is None
                prefix_path = planning / PREFIX_NAME
                original = prefix_path.read_bytes()
                prefix_path.chmod(0o600)
                try:
                    with prefix_path.open("r+b") as stream:
                        stream.write(bytes([original[0] ^ 1]))
                    stale = report(
                        root,
                        "learner",
                        game_id,
                        position_id,
                        alternative,
                        "recent",
                        proof_kind="forcing_response",
                    )
                    assert stale["public_preparation"] is None
                finally:
                    with prefix_path.open("r+b") as stream:
                        stream.write(original[:1])
                    prefix_path.chmod(0o400)
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before


def _opening_fit_route(monkeypatch, tmp_path):
    """A normal choices request admits current owned evidence and public windows in memory."""
    import html
    import re
    import sqlite3
    import time
    from contextlib import nullcontext
    from pathlib import Path

    import pytest

    import chess_coach.opening_course_public as coursepublic
    import chess_coach.opening_profile_lookup as lookup
    import chess_coach.opening_profile_read as profile_read
    import chess_coach.opening_unfamiliar_guard as guard
    import chess_coach.opening_unfamiliar_public as unpublic
    import chess_coach.web_unfamiliar_course as course_web
    import chess_coach.web_unfamiliar_measure as web
    from chess_coach import purpose_worker
    from chess_coach.deep_selection_source import learner_key
    from chess_coach.opening_fit_owned import _game
    from chess_coach.opening_fit_owned_summary import summarize
    from chess_coach.opening_profile_index import INDEX_NAME
    from chess_coach.opening_snapshot import import_snapshot
    from chess_coach.opening_storage import position_key
    from chess_coach.opening_unfamiliar_course import preview as course_preview
    from chess_coach.purpose_lines import native
    from chess_coach.purpose_request import create

    real_course_planning = coursepublic.planning
    real_course_identity = coursepublic._identity
    real_course_private = coursepublic._private_file
    owned = Database(":memory:")
    owned.initialize()
    import_snapshot(owned)
    real_connect = sqlite3.connect
    public = real_connect("file:opening-fit-test?mode=memory&cache=shared", uri=True)
    public.executescript(
        "CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);"
        "CREATE TABLE games(id INTEGER PRIMARY KEY,context TEXT NOT NULL,site TEXT NOT NULL,"
        "total_plies INTEGER NOT NULL);"
        "CREATE TABLE moves(game_id INTEGER,ply INTEGER,parent TEXT,san TEXT,uci TEXT,"
        "shapes TEXT,PRIMARY KEY(game_id,ply));"
        "CREATE INDEX profile_edge ON moves(parent,uci,game_id,ply);"
    )
    metadata = {
        "source_sha256": lookup.SOURCE_SHA256,
        "source_url": lookup.SOURCE,
        "source_archive": lookup.SOURCE_ARCHIVE,
        "source_month": lookup.SOURCE_MONTH,
        "license": lookup.LICENSE,
        "license_url": lookup.LICENSE_URL,
        "transform": lookup.TRANSFORM,
        "opening_graph": lookup.GRAPH_SHA256,
        "opening_version": lookup.VERSION,
        "structure_version": lookup.STRUCTURE_VERSION,
        "parent_plies": lookup.PARENT_PLIES,
        "window_plies": lookup.WINDOW_PLIES,
        "stored_plies": lookup.STORED_PLIES,
        "coverage": {
            "accepted": 20,
            "examined": 20,
            "excluded": 0,
            "duplicates": 0,
            "unknown_context": 0,
            "truncated": False,
        },
    }
    public.executemany(
        "INSERT INTO metadata VALUES (?,?)",
        [(key, json.dumps(value)) for key, value in metadata.items()],
    )
    low = "e3 e6 Nf3 Nf6 Be2 Be7 O-O O-O d3 d6 b3 b6 Bb2 Bb7 Nbd2 Nbd7 Re1 Re8 Bf1 Bf8"
    high = "Nf3 d5 e4 Nf6 d3 e6 Be2 Be7 O-O O-O Nbd2 Nbd7 Re1 Re8 b3 b6 Bb2 Bb7 Bf1 Bf8"
    for index in range(20):
        board = chess.Board()
        rows = []
        for ply, text in enumerate((low if index < 10 else high).split(), 1):
            move = board.parse_san(text)
            rows.append((index + 1, ply, position_key(board), board.san(move), move.uci(), "[]"))
            board.push(move)
        context = {
            "Date": "2026.09.01",
            "White": str(index),
            "Black": str(index + 20),
            "Event": "fixture",
            "Result": "1-0",
        }
        public.execute(
            "INSERT INTO games VALUES (?,?,?,?)", (index + 1, json.dumps(context), "", 20)
        )
        public.executemany("INSERT INTO moves VALUES (?,?,?,?,?,?)", rows)
    public.commit()

    def execute(_db, snapshot, _config, _deadline):
        board, position = snapshot["board"], snapshot["position"]
        pvs = ("e4d5 d8d5 b1c3 d5e5", "g1f3 d5e4 f3g5 e4e3")
        raw = [
            {
                "pv": [chess.Move.from_uci(move) for move in line.split()],
                "score": chess.engine.PovScore(chess.engine.Cp(0), board.turn),
                "nodes": 500,
                "depth": 5,
                "time": 0.05,
            }
            for line in pvs
        ]
        lines, invalid = native(position, board, raw)
        assert not invalid
        result = {
            "scout": {"lines": lines},
            "final": {"lines": lines, "roots": ["e4d5", "g1f3"]},
            "engine": {},
            "runtime_engine": {},
        }
        return "complete", "comparable", result

    try:
        with monkeypatch.context() as patch:
            patch.setattr(purpose_worker, "deep_lock", lambda *_: nullcontext())
            patch.setattr(purpose_worker, "execute", execute)
            for index in range(3):
                pgn = (
                    f'[Event "Fixture"]\n[White "learner"]\n[Black "opponent{index}"]\n'
                    f'[UTCDate "2026.01.01"]\n[UTCTime "12:00:0{index}"]\n'
                    '[TimeControl "600+0"]\n[Result "*"]\n\n'
                    "1. e4 d5 2. exd5 Qxd5 3. Nc3 Qe5+ *\n"
                )
                ingest_pgn(owned, pgn)
                position = owned.connection.execute(
                    "SELECT id FROM positions WHERE game_id=? AND ply=3", (index + 1,)
                ).fetchone()[0]
                request_id = create(owned, position, "learner", engine_path=sys.executable)[
                    "request_id"
                ]
                assert purpose_worker.run(owned, request_id, "learner")["status"] == "complete"
                cycle = owned.connection.execute(
                    "INSERT INTO style_schedule_cycles(learner_key,sequence,coverage_json) VALUES(?,?,?)",
                    (
                        learner_key("learner"),
                        1 + 4 * index,
                        json.dumps(
                            {
                                "early_center_policy": "early-center-v1",
                                "early_center_targeted": True,
                            }
                        ),
                    ),
                ).lastrowid
                owned.connection.execute(
                    """INSERT INTO style_schedule_slots(cycle_id,kind,game_id,position_id,status,detail,request_id)
                    VALUES(?,'control',?,?,'complete','fixture',?)""",
                    (cycle, index + 1, position, request_id),
                )
                owned.connection.commit()

            def connect(path, *args, **kwargs):
                if INDEX_NAME in str(path):
                    return real_connect("file:opening-fit-test?mode=memory&cache=shared", uri=True)
                return real_connect(path, *args, **kwargs)

            patch.setattr(sqlite3, "connect", connect)
            fake_path, identity = Path("/synthetic") / INDEX_NAME, (1, 2, 3, 4, 5)
            patch.setattr(guard, "_index", lambda *_: (fake_path, identity))
            for module in (unpublic, coursepublic, profile_read):
                patch.setattr(module, "planning", lambda *_: (fake_path.parent, None))
                patch.setattr(module, "_private_file", lambda *_: True)
            for module in (unpublic, coursepublic):
                patch.setattr(module, "_identity", lambda *_: identity)
            patch.setattr(web, "database", lambda: owned)
            patch.setattr(course_web, "database", lambda: owned)
            patch.setattr("chess_coach.web_tactical_exposure.database", lambda: owned)
            app = create_app(
                db_path=":memory:",
                subject="learner",
                actor="fixture",
                corpus="test",
                login="fixture",
                origin="https://coach.invalid",
                project_root="/synthetic",
            )
            client = app.test_client()
            headers = {"Tailscale-User-Login": "fixture"}
            url = "/repertoire/unfamiliar?choices=1"
            version = course_preview(owned, "/synthetic", "learner")["version"]
            before = (owned.connection.total_changes, public.total_changes)
            protected = (
                "unified_sessions",
                "puzzle_sessions",
                "evidence_mappings",
                "training_items",
                "training_attempts",
            )
            snapshots = {
                table: [tuple(row) for row in owned.connection.execute(f"SELECT * FROM {table}")]
                for table in protected
            }
            page = client.get(url, base_url="https://coach.invalid", headers=headers)
            text = page.get_data(as_text=True)
            assert page.status_code == 200 and text.count("Learning opportunity fit") == 1
            assert "10 of 10 complete legal 20-ply games" in text
            assert "0 of 10 complete legal 20-ply games" in text
            assert "Public availability counts positions" in text and "time control" in text
            assert "<summary>How the center-choice check works</summary>" in text
            assert "Exploratory because a different covered branch" in text
            match = re.search(r'<a href="([^"]+)">Learning opportunity fit:', text)
            assert match and "move=g1f3" in html.unescape(match.group(1))
            selected = client.get(
                html.unescape(match.group(1)), base_url="https://coach.invalid", headers=headers
            )
            assert selected.status_code == 200 and b"Play White" in selected.data
            assert course_preview(owned, "/synthetic", "learner")["version"] == version
            assert owned.connection.total_changes > before[0] and public.total_changes == before[1]
            recorded = owned.connection.execute(
                "SELECT prompt_key FROM tactical_exposures WHERE subject=? AND kind='served' LIMIT 1",
                ("learner",),
            ).fetchone()
            assert recorded is not None
            from chess_coach.tactical_exposure_check import check as exposure_check

            assert exposure_check(owned, "learner", recorded[0]) == "provided"
            assert exposure_check(owned, "other", recorded[0]) == "not_recorded"
            assert {
                table: [tuple(row) for row in owned.connection.execute(f"SELECT * FROM {table}")]
                for table in protected
            } == snapshots

            # A cooperative expiry during actual PGN replay leaves the choices
            # available and lets the final source guard complete.
            import chess_coach.style_schedule_budget as schedule_budget

            with patch.context() as expired:
                expired.setattr(
                    schedule_budget, "reached", lambda: schedule_budget.DEADLINE.get() is not None
                )
                timed = client.get(url, base_url="https://coach.invalid", headers=headers)
            assert timed.status_code == 200 and b"All choices remain exploratory" in timed.data
            assert b"Learning opportunity fit" not in timed.data
            assert course_preview(owned, "/synthetic", "learner")["version"] == version

            # With no possible owned quorum, the costly style replay is skipped,
            # but checked public branch availability is still visible.
            import chess_coach.opening_fit_owned as fit_owned

            with patch.context() as sparse:
                sparse.setattr(
                    fit_owned,
                    "_relevant",
                    lambda *_: (
                        {"targeted": 0, "completed": 0, "unchecked": 0, "possible_games": 0},
                        {},
                    ),
                )
                sparse.setattr(
                    fit_owned,
                    "style_report",
                    lambda *_, **_k: pytest.fail("unnecessary style scan"),
                )
                sparse_page = client.get(url, base_url="https://coach.invalid", headers=headers)
            assert b"Learning opportunity fit" not in sparse_page.data
            assert b"10 of 10 complete legal 20-ply games" in sparse_page.data

            # Black first-turn context uses the opponent's exact UCI move.
            black = (
                '[Event "Black"]\n[White "opponent"]\n[Black "learner"]\n'
                '[UTCDate "2026.01.01"]\n[UTCTime "12:00:04"]\n'
                '[TimeControl "600+0"]\n[Result "*"]\n\n1. e4 e6 *\n'
            )
            ingest_pgn(owned, black)
            black_id = owned.connection.execute("SELECT MAX(id) FROM games").fetchone()[0]
            assert _game(owned, "learner", {"game_id": black_id}, "e2e4")[0] == "black"
            assert _game(owned, "learner", {"game_id": black_id}, "d2d4") is None

            # A changed original history removes that game from current owned evidence.
            owned.connection.execute(
                "UPDATE positions SET fen=fen || ' ' WHERE game_id=1 AND ply=3"
            )
            owned.connection.commit()
            stale = client.get(url, base_url="https://coach.invalid", headers=headers)
            assert stale.status_code == 200 and b"Learning opportunity fit" not in stale.data
            assert b"complete legal 20-ply games" in stale.data
            assert b"Exploratory because the owned choice evidence does not qualify" in stale.data

            rows = [
                {
                    "id": index,
                    "choice": "played_capture",
                    "date": f"2026-01-01T00:00:0{index}+00:00",
                    "time_control": "600+0",
                }
                for index in range(3)
            ]
            assert summarize(rows)["positive"]
            assert not summarize([{**row, "time_control": None} for row in rows])["positive"]
            for malformed in ("UNKNOWN", "nonsense", "0+0", "0600+0", "600+-1", "600+00"):
                assert not summarize([{**row, "time_control": malformed} for row in rows])[
                    "positive"
                ]
            assert not summarize([*rows, {**rows[0], "choice": "alternative_capture"}])["positive"]
            assert not summarize([{**row, "date": rows[0]["date"]} for row in rows])["positive"]

            from chess_coach.opening_fit_rank import rank

            candidates = [
                {"uci": move, "profile": {"center": {"valid": 10}}} for move in ("low", "high")
            ]
            counts = {
                "low": {"sampled": 5, "valid": 5, "available": 2},
                "high": {"sampled": 10, "valid": 10, "available": 10},
            }
            assert rank(candidates, counts, summarize(rows)) == "high"
            assert rank(candidates, counts, summarize(rows[:2])) is None
            assert (
                rank(candidates, {**counts, "low": {**counts["low"], "valid": 4}}, summarize(rows))
                is None
            )
            overlap = {**counts, "low": {"sampled": 10, "valid": 5, "available": 2}}
            assert rank(candidates, overlap, summarize(rows)) is None
            tied = {**counts, "low": {"sampled": 10, "valid": 10, "available": 10}}
            assert rank(candidates, tied, summarize(rows)) is None

            # Later-branch fit uses real imported PGNs and current owned choice reports.
            import hashlib

            import chess_coach.opening_reference_source as reference_source
            import chess_coach.web_opening_later as later_web
            import chess_coach.web_repertoire as repertoire_web
            from chess_coach.opening_fit_context_index import build as build_context
            from chess_coach.opening_fit_later import assess as later_assess
            from chess_coach.opening_profile_index import build as build_previous
            from chess_coach.opening_reference_source import SOURCE_NAME

            lines = (
                "e4 e5 Nf3 d5 exd5 Qxd5 Nc3 Qe6+ Be2 Nf6 O-O Bd6 d4 e4 Ne5 O-O Bf4 Nbd7 Nxd7 Bxd7",
                "e4 e5 Bc4 Nc6 Nf3 Nf6 d3 Be7 O-O O-O Re1 d6 c3 a6 Nbd2 b5 Bb3 Be6 Bc2 d5",
            )

            def make_public(unknown):
                values = []
                for branch, text in enumerate(lines):
                    for index in range(5):
                        game = chess.pgn.Game()
                        game.headers.update(
                            White=f"Public {branch}-{index}",
                            Black=f"Other {branch}-{index}",
                            Result="1-0",
                            Date="2026.09.01",
                        )
                        if not (unknown and branch == 1 and index == 0):
                            game.headers["TimeControl"] = "600+0"
                        board, node = game.board(), game
                        for san in text.split():
                            move = board.parse_san(san)
                            node = node.add_variation(move)
                            board.push(move)
                        values.append(str(game))
                return "\n\n".join(values)

            for name, unknown in (("known", False), ("unknown", True), ("legacy", False)):
                root_path = tmp_path / name
                directory = root_path / ".runtime" / "planning"
                directory.mkdir(parents=True, mode=0o700)
                archive = directory / SOURCE_NAME
                archive.write_bytes(b"synthetic bounded archive")
                sample_pgn = make_public(unknown)
                with patch.context() as source_patch:
                    source_patch.setattr(reference_source, "SOURCE_BYTES", archive.stat().st_size)
                    source_patch.setattr(
                        reference_source,
                        "SOURCE_SHA256",
                        hashlib.sha256(archive.read_bytes()).hexdigest(),
                    )
                    source_patch.setattr(
                        reference_source,
                        "_decode",
                        lambda _file, value=sample_pgn: (value.encode(), False),
                    )
                    build = build_previous if name == "legacy" else build_context
                    assert build(root_path, "learner")["accepted"] == 10

            def later_execute(_db, snapshot, _config, _deadline):
                board, position = snapshot["board"], snapshot["position"]
                pvs = ("e4d5 d8d5 b1c3 d5d6", "b1c3 d5e4 c3e4 f8b4")
                raw = [
                    {
                        "pv": [chess.Move.from_uci(move) for move in line.split()],
                        "score": chess.engine.PovScore(chess.engine.Cp(0), board.turn),
                        "nodes": 500,
                        "depth": 5,
                        "time": 0.05,
                    }
                    for line in pvs
                ]
                lines, invalid = native(position, board, raw)
                assert not invalid
                return (
                    "complete",
                    "comparable",
                    {
                        "scout": {"lines": lines},
                        "final": {"lines": lines, "roots": ["e4d5", "b1c3"]},
                        "engine": {},
                        "runtime_engine": {},
                    },
                )

            later_games = []
            patch.setattr(purpose_worker, "execute", later_execute)
            for index in range(3):
                own_pgn = (
                    f'[Event "Later fixture"]\n[White "learner"]\n[Black "later-{index}"]\n'
                    f'[UTCDate "2026.01.02"]\n[UTCTime "12:00:0{index}"]\n'
                    '[TimeControl "600+0"]\n[Result "*"]\n\n'
                    "1. e4 e5 2. Nf3 d5 3. exd5 Qxd5 4. Nc3 Qe6+ *\n"
                )
                ingest_pgn(owned, own_pgn)
                game_id = owned.connection.execute("SELECT MAX(id) FROM games").fetchone()[0]
                decision_id = owned.connection.execute(
                    "SELECT id FROM positions WHERE game_id=? AND ply=3", (game_id,)
                ).fetchone()[0]
                capture_id = owned.connection.execute(
                    "SELECT id FROM positions WHERE game_id=? AND ply=5", (game_id,)
                ).fetchone()[0]
                request_id = create(owned, capture_id, "learner", engine_path=sys.executable)[
                    "request_id"
                ]
                assert purpose_worker.run(owned, request_id, "learner")["status"] == "complete"
                cycle = owned.connection.execute(
                    "INSERT INTO style_schedule_cycles(learner_key,sequence,coverage_json) VALUES(?,?,?)",
                    (
                        learner_key("learner"),
                        101 + 4 * index,
                        json.dumps(
                            {
                                "early_center_policy": "early-center-v1",
                                "early_center_targeted": True,
                            }
                        ),
                    ),
                ).lastrowid
                owned.connection.execute(
                    "INSERT INTO style_schedule_slots(cycle_id,kind,game_id,position_id,status,detail,request_id) VALUES(?,'control',?,?,'complete','fixture',?)",
                    (cycle, game_id, capture_id, request_id),
                )
                owned.connection.commit()
                later_games.append((game_id, decision_id))
            board = chess.Board()
            board.push_san("e4")
            board.push_san("e5")
            choice = {"uci": "f1c4", "san": "Bc4", "child": "synthetic"}
            decision = {
                "game_id": later_games[0][0],
                "position_id": later_games[0][1],
                "ply": 3,
                "color": "white",
                "fen": board.fen(),
                "played": "Nf3",
                "played_uci": "g1f3",
                "opening": {
                    "source_url": "https://example.invalid",
                    "version": "fixture",
                    "content_revision": 1,
                },
                "analysis": {"status": "unavailable"},
                "catalog": {"parent": position_key(board), "items": [choice], "truncated": False},
            }
            outcome = later_assess(owned, tmp_path / "known", "learner", decision, choice)
            assert outcome["status"] == "checked"
            assert outcome["owned"]["branches"]["g1f3"]["games"] == 3
            assert outcome["owned"]["branches"]["g1f3"]["played_capture"] == 3
            assert outcome["public"]["g1f3"]["available"] == 5
            assert outcome["public"]["f1c4"]["available"] == 0
            assert outcome["recommended"] == "g1f3"
            uncertain = later_assess(owned, tmp_path / "unknown", "learner", decision, choice)
            assert uncertain["public"]["f1c4"]["unknown_control"] == 1
            assert uncertain["recommended"] is None
            with patch.context() as legacy_source:
                legacy_source.setattr(sqlite3, "connect", real_connect)
                legacy = later_assess(owned, tmp_path / "legacy", "learner", decision, choice)
            assert legacy["public"]["g1f3"]["unknown_control"] == 5
            assert legacy["recommended"] is None

            # A qualifying choice before a later decision is not attributed to that branch.
            later_board = chess.Board()
            for san in lines[0].split()[:6]:
                later_board.push_san(san)
            later_decision = {
                **decision,
                "ply": 7,
                "fen": later_board.fen(),
                "played_uci": "b1c3",
                "catalog": {**decision["catalog"], "parent": position_key(later_board)},
            }
            later_outcome = later_assess(
                owned, tmp_path / "known", "learner", later_decision, choice
            )
            assert later_outcome["public"]["b1c3"]["valid"] == 5
            assert later_outcome["public"]["b1c3"]["available"] == 0
            assert later_outcome["owned"]["excluded"]["before_decision"] >= 3
            assert later_outcome["recommended"] is None

            # Existing browser gating accepts the qualified legal same-search rehearsal.
            comparison = {
                "status": "complete",
                "work": {"nodes": 100},
                "lines": [
                    {"root_move": "g1f3", "pv": "g1f3 d7d5 e4d5", "score_value": 0, "depth": 5},
                    {"root_move": "f1c4", "pv": "f1c4 b8c6 g1f3", "score_value": 0, "depth": 5},
                ],
            }
            with patch.context() as browser:
                browser.setattr(repertoire_web, "database", lambda: owned)
                browser.setattr(later_web, "database", lambda: owned)
                browser.setattr(repertoire_web, "inspect", lambda *_args, **_kwargs: decision)
                browser.setattr(
                    repertoire_web, "statuses", lambda *_args, **_kwargs: {"f1c4": comparison}
                )
                browser.setitem(app.config, "PROJECT_ROOT", str(tmp_path / "known"))
                browser_url = f"/repertoire/games/{later_games[0][0]}/openings/{later_games[0][1]}?opportunities=f1c4"
                before_read = (owned.connection.total_changes, public.total_changes)
                page = client.get(browser_url, base_url="https://coach.invalid", headers=headers)
                assert (
                    page.status_code == 200 and b"Later center-learning opportunities" in page.data
                )
                assert b"5 of 5 valid public examples" in page.data
                assert b"bounded examples support more later opportunities for Nf3" in page.data
                assert (owned.connection.total_changes, public.total_changes) == before_read
                comparison["lines"][1]["score_value"] = -51
                rejected = client.get(
                    browser_url, base_url="https://coach.invalid", headers=headers
                )
                assert b"lacks a current qualified same-search rehearsal" in rejected.data

            # Acquire, decode and index a recent CC0 prefix using a synthetic HTTP provider.
            import base64
            import random
            import subprocess

            import httpx

            from chess_coach.opening_recent_acquire import acquire
            from chess_coach.opening_recent_index import build as build_recent
            from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME, URL

            def rated_game(
                branch, number, control, *, missing_rating=False, berserk=False, moves=None
            ):
                game = chess.pgn.Game()
                game.headers.update(
                    Event="Rated Blitz game",
                    White=f"Reference {branch}-{number}",
                    Black=f"Peer {branch}-{number}",
                    Result="1-0",
                    Date="2026.10.01",
                    TimeControl=control,
                    WhiteElo="1700",
                    BlackElo="1650",
                )
                if missing_rating:
                    del game.headers["WhiteElo"]
                if berserk:
                    game.headers["WhiteBerserk"] = "true"
                board, node = game.board(), game
                for san in (moves or lines[branch]).split():
                    move = board.parse_san(san)
                    node = node.add_variation(move)
                    board.push(move)
                return str(game)

            def long_line(start, *, repeated=False):
                board, moves = chess.Board(), []
                for san in start.split():
                    move = board.parse_san(san)
                    moves.append(board.san(move))
                    board.push(move)
                while len(moves) < (100 if repeated else 130):
                    if repeated and len(moves) == 60:
                        for uci in ("f3g5", "g8h8", "g5f3", "h8g8"):
                            move = board.parse_uci(uci)
                            moves.append(board.san(move))
                            board.push(move)
                        continue
                    for move in sorted(board.legal_moves, key=lambda value: value.uci()):
                        if move.promotion:
                            continue
                        following = board.copy()
                        following.push(move)
                        if not following.is_repetition(2) and not following.is_game_over(
                            claim_draw=True
                        ):
                            moves.append(board.san(move))
                            board.push(move)
                            break
                    else:
                        pytest.fail("synthetic legal continuation unavailable")
                return moves

            long_moves = long_line(lines[0])
            alternative_long_moves = long_line(lines[1], repeated=True)
            rated_games = [rated_game(0, i, "300+0") for i in range(12)]
            rated_games += [rated_game(0, 100, "600+0", berserk=True)]
            rated_games += [rated_game(0, 101, "600+0", missing_rating=True)]
            supported_capture = (
                "e4 e5 Bc4 Nc6 Nf3 a6 Nc3 Na5 Nxe5 Nxc4 Nxc4 d5 exd5 Qxd5 Ne3 Qd8 O-O Nf6 Re1 Be7"
            )
            supported_fork = (
                "e4 e5 Nf3 g5 Nxe5 d5 Bb5+ Qd7 exd5 Qxb5 Nxf7 Kxf7 h3 Qxd5 b3 Qxb3 axb3 Bxh3 d3 Nc6"
            )
            nomination_fork = (
                "e4 Nc6 Nf3 e5 Bc4 Nb8 Bf1 g5 Nxe5 d5 Bb5+ Qd7 exd5 Qxb5 "
                "Nxf7 Kxf7 h3 Qxd5 b3 Qxb3 axb3 Bxh3 Qg4 Ne7"
            )
            rated_games.append(rated_game(0, 299, "1800+0", moves=nomination_fork))
            rated_games.append(
                rated_game(0, 300, "1800+0", moves=" ".join(long_line(nomination_fork)))
            )
            # Same decision, independent synthetic public games: bounded style
            # contrast and a separate candidate-branch material fork witness.
            fit_low = "e4 Nc6 Nf3 e5 Nxe5 Nxe5 a3 a5 Ra2 a4 Ra1 Ra5 Ra2 Ra6 Ra1 Ra7 Ra2 Ra5 Ra1 Ra6"
            fit_quiet = (
                "e4 Nc6 Nf3 e5 Bc4 Nb8 Nc3 Nf6 d3 Be7 O-O O-O Re1 d6 Be3 c6 Qd2 Nbd7 Rad1 Re8"
            )
            fork_alternative = (
                "e4 Nc6 Nf3 e5 Nc3 a6 Bc4 Nb8 Bf1 g5 Nxe5 d5 Bb5+ Qd7 exd5 Qxb5 "
                "Nxf7 Kxf7 h3 Qxd5 b3 Qxb3 axb3 Bxh3 Qg4 Ne7"
            )
            rated_games += [
                rated_game(0, 310, "1800+0", moves=" ".join(nomination_fork.split()[:20]))
            ]
            rated_games += [rated_game(0, 311 + i, "1800+0", moves=fit_quiet) for i in range(2)]
            rated_games += [rated_game(0, 320 + i, "1800+0", moves=fit_low) for i in range(5)]
            rated_games.append(rated_game(0, 330, "1800+0", moves=fork_alternative))
            continuation_fork = (
                "e4 e5 Nf3 g5 Nxe5 d5 Bb5+ Qd7 exd5 Qxb5 Nxf7 Kxf7 h3 Qxd5 b3 Qxb3 "
                "axb3 Bxh3 Rg1 h6 Rf1 c6 c3 Ne7 Rg1 c5 Ra2 Rh7 Rb2 b6 Rc2 Rh8 "
                "Rf1 Nf5 Rh1 Nd6 Na3 Ne8 d3 Nc6"
            )
            # Synthetic legal histories, with recorded action at the witnessed decision.
            pre_history_text = (
                "e2e4 e7e5 g1f3 f8e7 f3e5 e7a3 b1a3 f7f6 e5d7 g8e7 d7f6 g7f6 d2d3 "
                "d8d3 d1d3 c8h3 g2h3 c7c5 d3d2 e8f8 d2g5 f6g5 c1g5 f8f7 f2f4 e7c6 "
                "g5d8 h8d8 a3c4 a7a6 e1e2 c6e5 a1c1 d8g8 c4e3 b7b5 e3d1 c5c4 c1b1 "
                "e5g6 h3h4 g6f4 e2f3 f7f6 f1c4 b5c4 h2h3 f4h3 a2a4 g8d8 f3g4 f6e6 "
                "d1e3 d8c8"
            )
            pre_history = pre_history_text.split()
            created_history_text = (
                "e2e4 e7e5 f1c4 b7b6 c4f7 e8f7 g1h3 g8h6 h1g1 f7e8 g1f1 d8g5 h3g5 "
                "f8b4 g5h7 c8a6 f1h1 b4d2 c1d2 h6g8 d2e3 h8h7 e3b6 c7b6 d1d7 e8d7 "
                "a2a3 h7h2 h1h2 d7d6 a1a2 a6e2 e1e2 d6c5 f2f4 e5f4 h2h1 c5c4 b2b4 "
                "g7g6 h1e1 g8e7 a3a4 c4b4 e2f1 b6b5 a4b5 b4b5 a2a7 a8a7 f1g1 f4f3 "
                "g2f3 a7a6 e4e5 a6a8 b1d2 e7d5 d2b1 d5c3 e1e3 c3b1 f3f4 a8a7 e3e2 "
                "a7c7 e2g2 c7c2 g2c2 b1c3"
            )
            created_history = created_history_text.split()
            prevention_fixtures = {
                "pre_existing": {"history": pre_history, "recorded": "e3f1"},
                "created": {"history": created_history, "recorded": "c2c1"},
                "pre_existing_good": {"history": pre_history, "recorded": "g4h5"},
            }

            checked_lines = (
                lines[0] + " Bh6 Bxh2+ Kxh2 Qe5+ Kg1 Qb5 Qc1 g5 Nd1 Nd5 b3 Qb6 Qf4 a6",
                lines[1] + " h4 g6 Nd4 Nxd4 b3 Nf3+ Qxf3 Kh8 Bb2 Qb8 Rab1 Bc5 Rec1 Kg8",
            )
            rated_games += [
                rated_game(
                    branch,
                    200 + i,
                    "600+0",
                    moves=(
                        supported_capture
                        if branch == 1 and i == 0
                        else supported_fork
                        if branch == 0 and i == 0
                        else continuation_fork
                        if branch == 0 and i == 1
                        else " ".join(alternative_long_moves)
                        if branch == 1 and i == 2
                        else checked_lines[branch]
                        if (branch == 0 and i == 4) or (branch == 1 and i == 3)
                        else lines[1]
                        + " Nd4 exd4 Nf1 Bf5 h3 Bd6 Nd2 Bh2+ Kxh2 Qd6+ f4 Rfb8 Rh1 Re8"
                        if branch == 1 and i == 4
                        else None
                    ),
                )
                for branch in (0, 1)
                for i in range(5)
            ]
            queenless = "e4 e5 Nf3 Nc6 Bb5 a6 Bxc6 dxc6 Nxe5 Qd4 Nf3 Qxe4+ Qe2 Qxe2+ Kxe2 Kd7"
            promotion = "e4 e5 Nf3 h5 a4 h4 a5 h3 a6 hxg2 axb7 gxh1=Q bxa8=Q"
            rated_games += [
                rated_game(0, 300, "600+0", moves=queenless),
                rated_game(0, 301, "600+0", moves=promotion),
                rated_game(0, 302, "600+0", moves=" ".join(long_moves)),
            ]
            noise = base64.b64encode(random.Random(743).randbytes(1_400_000)).decode()
            synthetic = ("\n\n".join(rated_games) + "\n\n{" + noise).encode()
            compressed = subprocess.run(
                ["/usr/bin/zstd", "-q", "-c"], input=synthetic, stdout=subprocess.PIPE, check=True
            ).stdout
            assert len(compressed) > PREFIX_BYTES
            prefix = compressed[:PREFIX_BYTES]
            recent_root = tmp_path / "recent"
            recent_planning = recent_root / ".runtime" / "planning"
            recent_planning.mkdir(parents=True, mode=0o700)
            requests = []

            def respond(request):
                requests.append(request)
                assert str(request.url) == URL
                assert request.headers["range"] == f"bytes=0-{PREFIX_BYTES - 1}"
                assert "authorization" not in request.headers and "cookie" not in request.headers
                return httpx.Response(
                    206,
                    headers={
                        "Content-Range": f"bytes 0-{PREFIX_BYTES - 1}/{PREFIX_BYTES * 2}",
                        "Content-Length": str(PREFIX_BYTES),
                        "ETag": '"synthetic"',
                    },
                    content=prefix,
                    request=request,
                )

            invalid_root = tmp_path / "invalid-response"
            (invalid_root / ".runtime" / "planning").mkdir(parents=True, mode=0o700)
            with (
                httpx.Client(
                    transport=httpx.MockTransport(
                        lambda request: httpx.Response(200, content=b"not a range", request=request)
                    )
                ) as fake,
                pytest.raises(ValueError, match="requested range"),
            ):
                acquire(invalid_root, "learner", client=fake)
            assert not (invalid_root / ".runtime" / "planning" / PREFIX_NAME).exists()
            retry_root = tmp_path / "retry-response"
            (retry_root / ".runtime" / "planning").mkdir(parents=True, mode=0o700)
            with httpx.Client(
                transport=httpx.MockTransport(
                    lambda request: httpx.Response(
                        429, headers={"Retry-After": "120"}, request=request
                    )
                )
            ) as fake:
                with pytest.raises(ValueError, match="retry delay"):
                    acquire(retry_root, "learner", client=fake)
                with pytest.raises(ValueError, match="remains active"):
                    acquire(retry_root, "learner", client=fake)
            with httpx.Client(transport=httpx.MockTransport(respond)) as fake:
                receipt = acquire(recent_root, "learner", client=fake)
                with pytest.raises(ValueError, match="already exists"):
                    acquire(recent_root, "learner", client=fake)
            assert len(requests) == 1 and not receipt["whole_archive_checksum_verified"]
            assert (recent_planning / PREFIX_NAME).stat().st_size == PREFIX_BYTES
            coverage = build_recent(recent_root, "learner")
            assert coverage["accepted"] == 38 and coverage["truncated"]
            from chess_coach.opening_profile_source import profile as recent_before_history

            unavailable = recent_before_history(
                owned, recent_root, "learner", decision, "g1f3", "recent", time.monotonic() + 30
            )
            assert unavailable["later_history"]["status"] == "unavailable"
            from chess_coach.opening_recent_source import INDEX_NAME as OLD_INDEX

            old_index = recent_planning / OLD_INDEX
            old_index_hash = hashlib.sha256(old_index.read_bytes()).hexdigest()
            import chess_coach.ops_opening_recent_import as recent_cli

            with patch.context() as history_cli:
                history_cli.setenv("CHESS_SUBJECT", "learner")
                history_cli.setattr(
                    sys,
                    "argv",
                    ["opening-recent", "build-full-history", "--project-root", str(recent_root)],
                )
                recent_cli.main()
            assert hashlib.sha256(old_index.read_bytes()).hexdigest() == old_index_hash
            from chess_coach.opening_full_history_build import INDEX_NAME as FULL_INDEX

            full_index = recent_planning / FULL_INDEX
            assert full_index.stat().st_mode & 0o777 == 0o400
            assert full_index.stat().st_size <= 20_000_000

            # Over-limit records are excluded before claiming legal validation.
            from chess_coach.opening_full_history_parse import parser as full_parser
            from chess_coach.opening_full_history_store import MAX_BYTES, configure
            from chess_coach.opening_full_history_summary import summarize as full_summary

            excessive = chess.pgn.Game()
            node = excessive
            for ply in range(513):
                node = node.add_variation(chess.Move.from_uci("g1f3" if ply % 2 == 0 else "g8f6"))
            rejected = [0]
            assert full_parser(lambda: None, rejected)(excessive, "", 1) is None
            assert rejected == [1]
            import io

            from chess_coach.opening_reference_visitor import read_game as read_timed_game

            visits = [0]

            def expire_mid_game():
                visits[0] += 1
                if visits[0] == 5:
                    raise TimeoutError("synthetic deadline")

            with pytest.raises(TimeoutError):
                read_timed_game(io.StringIO("1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 1-0"), expire_mid_game)
            from chess_coach.public_training_pgn_lex import valid_movetext

            visits[0] = 0
            with pytest.raises(TimeoutError):
                valid_movetext("1. e4 e5 2. Nf3 Nc6 1-0", check=expire_mid_game)
            limited = real_connect(":memory:")
            configure(limited, time.monotonic() + 30)
            page_size = limited.execute("PRAGMA page_size").fetchone()[0]
            max_pages = limited.execute("PRAGMA max_page_count").fetchone()[0]
            assert page_size * max_pages <= MAX_BYTES
            limited.execute("INSERT INTO histories VALUES(?,?,?)", (1, "0" * 64, "[]"))
            unavailable_history = full_summary(
                limited, [(1, 2, "{}")], decision, "g1f3", time.monotonic() + 30
            )
            assert unavailable_history["unsupported"] == 1
            interrupted_history = full_summary(
                limited, [(1, 2, "{}")], decision, "g1f3", time.monotonic() - 1
            )
            assert interrupted_history["incomplete"] == 1 and interrupted_history["interrupted"]
            limited.close()
            import tempfile

            from chess_coach.opening_reference_decode import decode

            with tempfile.TemporaryFile(dir=recent_planning) as broken:
                broken.write(b"invalid compressed data")
                broken.seek(0)
                with pytest.raises(ValueError, match="could not be decoded"):
                    decode(broken, allow_partial=True)
            recent = later_assess(owned, recent_root, "learner", decision, choice, source="recent")
            assert recent["status"] == "checked"
            assert recent["public"]["g1f3"]["excluded_context"] == 13
            assert recent["public"]["g1f3"]["unknown_context"] == 1
            assert recent["public"]["g1f3"]["matched_candidates"] == 8
            assert recent["public"]["g1f3"]["available"] == 6
            assert recent["recommended"] == "g1f3"
            from chess_coach.opening_profile_source import profile as matched_profile

            profile = matched_profile(
                owned, recent_root, "learner", decision, "g1f3", "recent", time.monotonic() + 30
            )
            assert profile["decision_ply"] == 3 and profile["control"] == "600+0"
            assert (
                profile["matched_candidates"],
                profile["excluded_context"],
                profile["unknown_context"],
            ) == (8, 13, 1)
            assert profile["games"] == 8 and profile["source_metadata"]["source_month"] == "2026-10"
            assert all(not item["site"] for item in profile["examples"])
            assert profile["queens"]["one_each"] == 8
            assert profile["queens"]["queenless_observed"] == 1
            assert profile["queens"]["one_or_imbalanced"] == 3
            late = profile["later_history"]
            assert late["status"] == "complete" and late["matched_candidates"] == 8
            assert late["example"]["example"]["ply"] > 88
            assert late["example"]["example"]["window_start"] == late["example"]["total_plies"] - 35
            assert late["example"]["example"]["window_end"] == late["example"]["total_plies"]
            assert late["censored"] >= 1 and late["ended_before_later"] >= 1
            assert late["example"]["record_ended"] and not late["example"]["board_terminal"]
            assert late["coverage"]["over_512_unvalidated"] == 0
            assert late["policy"]["tail_positions"] == 36
            assert late["policy"]["maximum_game_plies"] == 512
            assert profile["check_responses"]["played_king"] >= 1
            assert profile["check_responses"]["example"]["played"]["kind"] == "king"
            assert profile["check_responses"]["unsupported"] >= 1
            assert len(profile["index_sha256"]) == 64
            assert profile["queens"]["unsupported"] == 1
            assert profile["queens"]["ended"] == 5 and profile["queens"]["cutoff"] == 2
            from chess_coach.opening_profile_recent import profile as recent_profile

            qboard = chess.Board()
            for san in queenless.split()[:14]:
                qboard.push_san(san)
            qdecision = {"ply": 15, "catalog": {"parent": position_key(qboard)}}
            on_capture = recent_profile(
                recent_root, "learner", qdecision, "e1e2", "600+0", time.monotonic() + 30
            )
            assert on_capture["games"] == 1
            assert on_capture["queens"]["start_imbalanced"] == 1
            assert on_capture["queens"]["queenless_observed"] == 1
            qboard.push_san("Kxe2")
            qdecision = {"ply": 16, "catalog": {"parent": position_key(qboard)}}
            already = recent_profile(
                recent_root, "learner", qdecision, "e8d7", "600+0", time.monotonic() + 30
            )
            assert already["queens"]["preexisting_queenless"] == 1
            assert already["queens"]["queenless_observed"] == 0
            frontier_board = chess.Board()
            for san in long_moves[:19]:
                frontier_board.push_san(san)
            frontier_move = frontier_board.parse_san(long_moves[19]).uci()
            frontier = recent_profile(
                recent_root,
                "learner",
                {"ply": 20, "catalog": {"parent": position_key(frontier_board)}},
                frontier_move,
                "600+0",
                time.monotonic() + 30,
            )
            assert frontier["queens"]["frontier"] == 1
            assert frontier["check_responses"]["frontier"] == 1

            # Checkmate is terminal; a checked final position without a reply is unknown.
            from chess_coach.opening_check_response_replay import replay as check_replay

            memory = real_connect(":memory:")
            memory.execute(
                "CREATE TABLE moves(game_id INTEGER, ply INTEGER, parent TEXT, uci TEXT, san TEXT)"
            )
            one_reply = "b3 g5 a3 Bg7 d3 Bxa1 Kd2 Be5 h3 Nf6 Ke1 Nc6 f4 d5 Bb2 gxf4 Nd2 Ng8 Nc4 e6 Nd2 Qh4+ g3"
            for game_no, text in enumerate(
                ("f3 e5 g4 Qh4#", "e4 e5 Bc4 Be7 d4 Bb4+", one_reply), 1
            ):
                board = chess.Board()
                for ply, san in enumerate(text.split(), 1):
                    move = board.parse_san(san)
                    memory.execute(
                        "INSERT INTO moves VALUES(?,?,?,?,?)",
                        (game_no, ply, position_key(board), move.uci(), board.san(move)),
                    )
                    board.push(move)
            initial = {"ply": 1, "catalog": {"parent": position_key(chess.Board())}}
            mate = check_replay(memory, 1, 4, initial, "f2f3", time.monotonic() + 30)
            assert mate["status"] == "ended" and mate["events"][0]["checkmate"]
            assert mate["events"][0]["legal_responses"] == 0
            pending = check_replay(memory, 2, 6, initial, "e2e4", time.monotonic() + 30)
            assert pending["status"] == "ended" and pending["unanswered"]
            assert not pending["events"]
            forced = check_replay(memory, 3, 23, initial, "b2b3", time.monotonic() + 30)
            assert any(item["legal_responses"] == 1 for item in forced["events"])
            from chess_coach.opening_check_response_summary import summarize as check_summary

            interrupted = check_summary(
                memory, [(2, 6, "{}")], initial, "e2e4", "600+0", time.monotonic() - 1
            )
            assert interrupted["interrupted"] and interrupted["preparation_incomplete"] == 1
            memory.close()
            owned.connection.execute("BEGIN")
            owned.connection.execute(
                "UPDATE games SET time_control=NULL WHERE id=?", (decision["game_id"],)
            )
            unknown_control = matched_profile(
                owned,
                recent_root,
                "learner",
                decision,
                "g1f3",
                "recent",
                time.monotonic() + 30,
            )
            assert unknown_control["control"] == "unknown" and unknown_control["games"] == 0
            assert unknown_control["check_responses"]["status"] == "unavailable"
            assert unknown_control["unknown_context"] >= 8
            owned.connection.rollback()
            import chess_coach.opening_profile_recent as recent_reader

            locate = recent_reader.locate
            calls = []

            def changed_source(*args):
                current = locate(*args)
                calls.append(current)
                return current if len(calls) == 1 else (current[0], ("changed",), *current[2:])

            with patch.context() as changed:
                changed.setattr(recent_reader, "locate", changed_source)
                assert (
                    matched_profile(
                        owned,
                        recent_root,
                        "learner",
                        decision,
                        "g1f3",
                        "recent",
                        time.monotonic() + 30,
                    )
                    is None
                )
            missing = matched_profile(
                owned,
                tmp_path / "not-present",
                "learner",
                decision,
                "g1f3",
                "recent",
                time.monotonic() + 30,
            )
            assert missing is None
            exact_later = matched_profile(
                owned,
                recent_root,
                "learner",
                later_decision,
                "b1c3",
                "recent",
                time.monotonic() + 30,
            )
            assert exact_later["decision_ply"] == 7 and exact_later["games"] == 4
            wrong_ply = matched_profile(
                owned,
                recent_root,
                "learner",
                {**later_decision, "ply": 9},
                "b1c3",
                "recent",
                time.monotonic() + 30,
            )
            assert wrong_ply["games"] == 0
            comparison["lines"][1]["score_value"] = 0
            with patch.context() as browser:
                browser.setattr(repertoire_web, "database", lambda: owned)
                browser.setattr(later_web, "database", lambda: owned)
                browser.setattr(repertoire_web, "inspect", lambda *_args, **_kwargs: decision)
                browser.setattr(
                    repertoire_web, "statuses", lambda *_args, **_kwargs: {"f1c4": comparison}
                )
                browser.setitem(app.config, "PROJECT_ROOT", str(recent_root))
                import chess_coach.web_opening_profile as profile_web

                browser.setattr(profile_web, "database", lambda: owned)
                browser.setattr(profile_web, "inspect", lambda *_args, **_kwargs: decision)
                import chess_coach.opening_explore_comparison as profile_comparison

                browser.setattr(
                    profile_comparison,
                    "statuses",
                    lambda *_args, **_kwargs: {"f1c4": comparison},
                )
                page = client.get(
                    browser_url + "&reference=recent",
                    base_url="https://coach.invalid",
                    headers=headers,
                )
                assert page.status_code == 200 and b"Recent CC0 standard-rated source" in page.data
                assert b"whole archive checksum was not verified" in page.data
                assert b"13 excluded and 1 with missing context" in page.data
                assert b"Recorded source ratings range from 1650 to 1700" in page.data
                assert (
                    b"nominal time control does not establish actual thinking time"
                    in page.data.lower()
                )
                match = re.search(
                    r'<a href="([^"]+)">Source and branch examples</a>', page.get_data(as_text=True)
                )
                assert match and "reference=recent" in html.unescape(match.group(1))
                profile_page = client.get(
                    html.unescape(match.group(1)), base_url="https://coach.invalid", headers=headers
                )
                assert profile_page.status_code == 200
                assert b"Recent rated sample for the exact move at ply 3" in profile_page.data
                assert b"Individual game links were not retained" in profile_page.data
                assert b"Observed queenless positions" in profile_page.data
                assert b"Observed check responses" in profile_page.data
                assert b"Later recorded positions" in profile_page.data
                assert b"Public archive example" in profile_page.data
                assert b"Public archive example" in profile_page.data
                assert b"do not establish accuracy" in profile_page.data
                assert b"A later queenless position was observed in 1 games" in profile_page.data
                assert b"Rehearse the checked lines" in profile_page.data
                comparison["lines"][1]["score_value"] = -51
                blocked = client.get(
                    html.unescape(match.group(1)), base_url="https://coach.invalid", headers=headers
                )
                assert b"Rehearse the checked lines" not in blocked.data
                comparison["lines"][1]["score_value"] = 0

            # The standalone command reopens a project-contained copy read-only and
            # derives the decision from the actual classified owned game.
            from chess_coach.opening_classification import classify_game
            from chess_coach.opening_profile_cli_report import report as cli_profile
            from chess_coach.opening_snapshot import SOURCE, VERSION

            classify_game(owned, later_games[0][0], version=VERSION, source_url=SOURCE)

            # A long legal owned game must fit each source verification independently.
            long_game = chess.pgn.Game()
            long_game.headers.update(
                White="learner",
                Black="long fixture",
                Result="*",
                TimeControl="600+0",
                UTCDate="2026.01.02",
                UTCTime="12:01:00",
            )
            board, node = long_game.board(), long_game
            for san in lines[0].split():
                move = board.parse_san(san)
                node = node.add_variation(move)
                board.push(move)
            rng = random.Random(0)
            while len(board.move_stack) < 300:
                moves = list(board.legal_moves)
                rng.shuffle(moves)
                moves.sort(
                    key=lambda move: (
                        board.is_capture(move),
                        (board.piece_type_at(move.from_square) == chess.PAWN)
                        if board.halfmove_clock < 115
                        else (board.piece_type_at(move.from_square) != chess.PAWN),
                    )
                )
                for move in moves:
                    if move.promotion:
                        continue
                    following = board.copy()
                    following.push(move)
                    if not following.is_game_over(claim_draw=False):
                        node = node.add_variation(move)
                        board.push(move)
                        break
                else:
                    pytest.fail("long legal continuation unavailable")
            ingest_pgn(owned, str(long_game))
            long_id = owned.connection.execute("SELECT MAX(id) FROM games").fetchone()[0]
            long_position = owned.connection.execute(
                "SELECT id FROM positions WHERE game_id=? AND ply=3", (long_id,)
            ).fetchone()[0]
            classify_game(owned, long_id, version=VERSION, source_url=SOURCE)
            data = recent_root / ".runtime" / "data"
            data.mkdir()
            db_path = data / "synthetic.sqlite"
            copied = real_connect(db_path)
            owned.connection.backup(copied)
            copied.close()
            before = hashlib.sha256(db_path.read_bytes()).hexdigest()
            with patch.context() as cli:
                cli.setenv("CHESS_DB", str(db_path))
                cli.delenv("CHESS_SCHEMA_COMPAT", raising=False)
                report = cli_profile(recent_root, "learner", *later_games[0], "f1c4", "recent")
                assert report["decision_ply"] == 3 and report["played"]["games"] == 8
                assert report["played"]["queens"]["queenless_observed"] == 1
                assert report["public_preparation"] is None
                # Rechecking queue and proof bindings gives each the existing
                # bounded history scope while retaining one shared deadline.
                import chess_coach.opening_queue_binding as long_binding
                from chess_coach.opening_decision import inspect as long_inspect
                from chess_coach.opening_profile_cli_db import private_database
                from chess_coach.opening_queue_budget import BrowserBudget
                from chess_coach.opening_recommendation_paths import inputs as recommendation_inputs

                with cli.context() as long_config:
                    long_config.setattr(long_binding, "ENGINE", sys.executable)
                    with private_database(recent_root, "learner") as long_db:
                        long_decision = long_inspect(long_db, long_id, long_position, "learner")
                        long_budget = BrowserBudget(long_db)
                        long_budget.expires = min(long_budget.expires, time.monotonic() + 25)
                        from contextlib import contextmanager

                        import chess_coach.opening_measure_source as measure_source
                        import chess_coach.opening_public_proof_source as public_binding
                        import chess_coach.opening_recommendation_binding as recommendation_binding
                        from chess_coach.opening_queue_location import location as queue_location
                        from chess_coach.style_schedule_budget import history_budget

                        selections, actual_bindings = [], []
                        original_queue_selection = long_binding.selection
                        original_public_selection = public_binding.selection
                        original_tail = recommendation_binding._selected_binding
                        original_scope = long_budget.scope
                        timings, timing_counts = [], {}
                        timing_overflow = [0]

                        def timing(stage, started, error):
                            timing_counts[stage] = timing_counts.get(stage, 0) + 1
                            if len(timings) >= 16:
                                timing_overflow[0] += 1
                                return
                            timings.append(
                                {
                                    "stage": stage,
                                    "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
                                    "error_class": error,
                                }
                            )

                        def measured(stage, operation):
                            def call(*args, **kwargs):
                                started, error_class = time.monotonic(), None
                                try:
                                    return operation(*args, **kwargs)
                                except BaseException as error:
                                    error_class = type(error).__name__
                                    raise
                                finally:
                                    timing(stage, started, error_class)

                            return call

                        @contextmanager
                        def timed_scope(*args, **kwargs):
                            started, error_class = time.monotonic(), None
                            try:
                                with original_scope(*args, **kwargs):
                                    yield
                            except BaseException as error:
                                error_class = type(error).__name__
                                raise
                            finally:
                                timing("scope", started, error_class)

                        timed_queue = measured("queue", original_queue_selection)

                        def counted_queue(*args, **kwargs):
                            selections.append("queue")
                            return timed_queue(*args, **kwargs)

                        def counted_public(*args, **kwargs):
                            selections.append("public")
                            return original_public_selection(*args, **kwargs)

                        def capture_binding(*args, **kwargs):
                            value = original_tail(*args, **kwargs)
                            actual_bindings.append(value[0])
                            return value

                        with long_config.context() as counted:
                            counted.setattr(long_binding, "selection", counted_queue)
                            counted.setattr(public_binding, "selection", counted_public)
                            counted.setattr(
                                recommendation_binding, "_selected_binding", capture_binding
                            )
                            for stage in ("opening_source", "owned_source", "catalog"):
                                counted.setattr(
                                    measure_source,
                                    stage,
                                    measured(stage, getattr(measure_source, stage)),
                                )
                            counted.setattr(long_budget, "scope", timed_scope)
                            try:
                                watched = recommendation_inputs(
                                    long_db, recent_root, "learner", long_decision, long_budget
                                )
                            except BaseException as error:
                                error.add_note(
                                    "opening-selection-timing "
                                    + json.dumps(
                                        {
                                            "events": timings,
                                            "counts": timing_counts,
                                            "overflow": timing_overflow[0],
                                        },
                                        sort_keys=True,
                                    )
                                )
                                raise
                        assert watched and len(watched) <= 200
                        assert selections == ["queue"] and len(actual_bindings) == 1
                        deadline = time.monotonic() + 25
                        with history_budget(deadline=deadline):
                            standalone, _ = public_binding.binding(
                                long_db,
                                recent_root,
                                "learner",
                                long_id,
                                long_position,
                                long_decision["catalog"]["items"][0]["uci"],
                                deadline,
                            )
                        assert actual_bindings[0] == standalone

                        # Exercise the real short-history transaction and currentness guards
                        # on an independent synthetic database, preserving the original copy.
                        guard_path = data / "recommendation-binding-guard.sqlite"
                        source_copy = real_connect(db_path)
                        guard_copy = real_connect(guard_path)
                        try:
                            source_copy.backup(guard_copy)
                            assert (
                                guard_copy.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
                            )
                        finally:
                            source_copy.close()
                            guard_copy.close()
                        guard_db = Database(guard_path)
                        try:
                            short = long_inspect(
                                guard_db, later_games[0][0], later_games[0][1], "learner"
                            )
                            short_move = short["catalog"]["items"][0]["uci"]
                            event = guard_db.connection.execute(
                                "SELECT event FROM games WHERE id=?", (later_games[0][0],)
                            ).fetchone()[0]
                            assert isinstance(event, str) and event
                            _, database_key = queue_location(guard_db, recent_root, "learner")

                            def guard_budget():
                                value = BrowserBudget(guard_db)
                                value.expires = min(value.expires, time.monotonic() + 25)
                                return value

                            arguments = (
                                guard_db,
                                recent_root,
                                "learner",
                                short,
                                database_key,
                                short_move,
                            )
                            bad_database = [str(guard_path) + ".different", *database_key[1:]]
                            with pytest.raises(ValueError, match="opening database changed"):
                                recommendation_binding.bindings(
                                    guard_db,
                                    recent_root,
                                    "learner",
                                    short,
                                    bad_database,
                                    short_move,
                                    guard_budget(),
                                )

                            # Existing caller-owned transactions retain the original two-binding path.
                            fallback_calls = []
                            full_binding = recommendation_binding.proof_binding

                            def counted_full(*args, **kwargs):
                                fallback_calls.append(True)
                                return full_binding(*args, **kwargs)

                            caller_budget = guard_budget()
                            guard_db.connection.execute("BEGIN")
                            try:
                                with long_config.context() as caller_transaction:
                                    caller_transaction.setattr(
                                        recommendation_binding, "proof_binding", counted_full
                                    )
                                    recommendation_binding.bindings(*arguments, caller_budget)
                                assert fallback_calls == [True]
                                assert guard_db.connection.in_transaction
                            finally:
                                guard_db.connection.rollback()

                            # A changed index between its actual two lookups must refuse.
                            original_locate = public_binding.locate
                            locations = []

                            def changed_index(*args, **kwargs):
                                value = original_locate(*args, **kwargs)
                                locations.append(True)
                                return (
                                    value
                                    if len(locations) == 1
                                    else (value[0], ("changed",), *value[2:])
                                )

                            with long_config.context() as index_race:
                                index_race.setattr(public_binding, "locate", changed_index)
                                with pytest.raises(ValueError, match="public reference changed"):
                                    recommendation_binding.bindings(*arguments, guard_budget())
                            assert len(locations) == 2 and not guard_db.connection.in_transaction

                            # A write by the caller connection must not be hidden by rollback.
                            def own_write(*args, **kwargs):
                                value = original_tail(*args, **kwargs)
                                guard_db.connection.execute(
                                    "CREATE TEMP TABLE binding_guard_test(value INTEGER)"
                                )
                                guard_db.connection.execute(
                                    "INSERT INTO binding_guard_test VALUES (1)"
                                )
                                return value

                            with long_config.context() as own_race:
                                own_race.setattr(
                                    recommendation_binding, "_selected_binding", own_write
                                )
                                with pytest.raises(ValueError, match="opening binding changed"):
                                    recommendation_binding.bindings(*arguments, guard_budget())
                            assert not guard_db.connection.in_transaction

                            # An independent committed source change must invalidate the held snapshot.
                            def external_write(*args, **kwargs):
                                value = original_tail(*args, **kwargs)
                                writer = real_connect(guard_path)
                                try:
                                    updated = writer.execute(
                                        "UPDATE games SET event=event || ? WHERE id=?",
                                        (" changed", later_games[0][0]),
                                    )
                                    assert updated.rowcount == 1
                                    writer.commit()
                                finally:
                                    writer.close()
                                return value

                            with long_config.context() as external_race:
                                external_race.setattr(
                                    recommendation_binding, "_selected_binding", external_write
                                )
                                with pytest.raises(ValueError, match="opening binding changed"):
                                    recommendation_binding.bindings(*arguments, guard_budget())
                            assert not guard_db.connection.in_transaction
                        finally:
                            guard_db.close()
                for branch in ("played", "alternative"):
                    tail = report[branch]["later_history"]
                    assert tail["example"]["example"]["ply"] > 52
                    assert (
                        tail["example"]["example"]["window_end"] == tail["example"]["total_plies"]
                    )
                assert report["played"]["later_history"]["example"]["example"]["ply"] > 88
                assert report["alternative"]["later_history"]["example"]["example"][
                    "repetition_observed"
                ]
                assert report["played"]["check_responses"]["played_king"] >= 1
                assert report["alternative"]["check_responses"]["played_capture"] >= 1
                assert report["alternative"]["check_responses"]["played_interposition"] >= 1
                assert report["alternative"]["check_responses"]["multiple_responses"] >= 1
                assert (
                    report["alternative"]["check_responses"]["example"]["played"]["kind"]
                    == "capture"
                )
                with pytest.raises(ValueError):
                    cli_profile(recent_root, "other", *later_games[0], "f1c4", "recent")

                # The actual offline CLI prepares both current and candidate branches.
                import contextlib
                import io
                import sys as public_prep_sys

                import chess_coach.opening_public_proof_replay as public_replay
                import chess_coach.ops_opening_profile as profile_cli

                cli.setenv("CHESS_SUBJECT", "learner")
                cli.setattr(
                    public_prep_sys,
                    "argv",
                    [
                        "opening-profile",
                        "--project-root",
                        str(recent_root),
                        "--game-id",
                        str(later_games[0][0]),
                        "--position-id",
                        str(later_games[0][1]),
                        "--alternative",
                        "f1c4",
                        "--reference",
                        "recent",
                        "--prepare-public",
                    ],
                )
                import types

                import chess_coach.opening_recent_capacity as recent_capacity
                from chess_coach.opening_queue_files import MAX_BYTES as SLOT_MAX_BYTES
                from chess_coach.opening_queue_write import staged

                # A bounded proof fits where the unchanged full-index allowance cannot.
                with cli.context() as scarce:
                    used_kib = (recent_capacity.PROJECT_LIMIT - 96 * 1024 * 1024) // 1024
                    scarce.setattr(
                        recent_capacity,
                        "subprocess",
                        types.SimpleNamespace(
                            run=lambda *_args, **_kwargs: types.SimpleNamespace(
                                stdout=str(used_kib)
                            )
                        ),
                    )
                    with pytest.raises(ValueError, match="project storage reserve"):
                        recent_capacity.check(recent_root, recent_planning)
                    with (
                        pytest.raises(ValueError, match="exceeds limit"),
                        staged(recent_planning / "oversized.json", {"x": "x" * SLOT_MAX_BYTES}),
                    ):
                        pytest.fail("oversized slot was accepted")
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        profile_cli.main()
                prepared = json.loads(output.getvalue())
                assert prepared["branches"]["played"]["selected"] > 0
                assert prepared["branches"]["alternative"]["selected"] > 0
                example = prepared["branches"]["alternative"]["example"]
                assert example["proof"]["status"] == "correct"
                assert example["proof"]["proven_gain_floor"] == 3
                assert prepared["branches"]["played"]["unsupported"] > 0
                artifact_names = set(recent_planning.glob("opening-public-proof-*.json"))
                assert len(artifact_names) == 1

                from chess_coach.opening_profile_cli_report import prepare_public

                long_prepared = prepare_public(
                    recent_root, "learner", long_id, long_position, "f1c4"
                )
                assert long_prepared["branches"]["alternative"]["example"]
                artifact_names = set(recent_planning.glob("opening-public-proof-*.json"))
                assert len(artifact_names) == 2

                # Existing v1 remains readable before and after the combined v2 preparation.
                legacy_hashes = {
                    path: hashlib.sha256(path.read_bytes()).hexdigest() for path in artifact_names
                }
                from chess_coach.opening_public_proof import PUBLICATION_WORKING

                with cli.context() as full_project:
                    used_kib = (
                        recent_capacity.PROJECT_LIMIT
                        - recent_capacity.RESERVE
                        - PUBLICATION_WORKING
                    ) // 1024 + 1
                    full_project.setattr(
                        recent_capacity,
                        "subprocess",
                        types.SimpleNamespace(
                            run=lambda *_args, **_kwargs: types.SimpleNamespace(
                                stdout=str(used_kib)
                            )
                        ),
                    )
                    with pytest.raises(ValueError, match="project storage reserve"):
                        prepare_public(recent_root, "learner", *later_games[0], "f1c4")
                with cli.context() as full_filesystem:
                    full_filesystem.setattr(
                        recent_capacity,
                        "subprocess",
                        types.SimpleNamespace(
                            run=lambda *_args, **_kwargs: types.SimpleNamespace(stdout="0")
                        ),
                    )
                    full_filesystem.setattr(
                        recent_capacity,
                        "shutil",
                        types.SimpleNamespace(
                            disk_usage=lambda *_: types.SimpleNamespace(
                                free=recent_capacity.RESERVE + PUBLICATION_WORKING - 1
                            )
                        ),
                    )
                    with pytest.raises(ValueError, match="filesystem storage reserve"):
                        prepare_public(recent_root, "learner", *later_games[0], "f1c4")
                assert set(recent_planning.glob("opening-public-proof-*.json")) == artifact_names
                assert all(
                    hashlib.sha256(path.read_bytes()).hexdigest() == value
                    for path, value in legacy_hashes.items()
                )
                fallback = cli_profile(recent_root, "learner", *later_games[0], "f1c4", "recent")
                assert (
                    fallback["public_preparation"]["version"]
                    == "public-opening-capture-preparation-v1"
                )
                cli.setattr(
                    public_prep_sys, "argv", [*public_prep_sys.argv[:-1], "--prepare-public-forks"]
                )
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    profile_cli.main()
                combined = json.loads(output.getvalue())
                assert combined["version"] == "public-opening-capture-fork-preparation-v2"
                assert combined["fork_policy"]["roots_per_game"] == 64
                assert combined["fork_policy"]["proofs_per_branch"] == 8
                for label in ("played", "alternative"):
                    assert combined["branches"][label]["forks"]["selected"] > 0
                fork = combined["branches"]["played"]["forks"]
                assert fork["material"] >= 1 and not fork["example"]["recorded"]
                assert fork["example"]["recorded_san"] == "d3"
                assert fork["example"]["candidate_san"] == "Qh5+"
                assert fork["example"]["kind"] == "material"
                assert fork["example"]["proof"]["minimum_gain"] == 3
                assert fork["example"]["proof"]["branches"]
                from chess_coach.opening_integrated_branch import branch_row as integrated_branch

                projected_fork = integrated_branch(combined["branches"]["played"], "fork", "played")
                assert projected_fork["material"] == fork["material"]
                assert projected_fork["examples"][0]["candidate_san"] == "Qh5+"
                assert (
                    projected_fork["examples"][0]["proof"]["targets"]
                    == fork["example"]["proof"]["targets"]
                )
                assert "branches" not in projected_fork["examples"][0]["proof"]
                assert fork["incomplete"] and (fork["root_limit"] or fork["proof_limit"])
                assert fork["roots"] <= 64 * fork["selected"] and fork["proofs"] <= 8
                assert combined["branches"]["alternative"]["example"]
                assert all(
                    hashlib.sha256(path.read_bytes()).hexdigest() == value
                    for path, value in legacy_hashes.items()
                )
                artifact_names = set(recent_planning.glob("opening-public-proof-*.json"))
                assert len(artifact_names) == 3

                initial_hashes = {
                    path: hashlib.sha256(path.read_bytes()).hexdigest() for path in artifact_names
                }
                cli.setattr(
                    public_prep_sys,
                    "argv",
                    [*public_prep_sys.argv, "--fork-window", "continuation"],
                )
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    profile_cli.main()
                later_proof = json.loads(output.getvalue())
                assert later_proof["version"] == "public-opening-capture-fork-continuation-v3"
                assert later_proof["fork_policy"]["offset"] == 36
                later_fork = later_proof["branches"]["played"]["forks"]
                assert later_fork["eligible"] >= later_fork["selected"] > 0
                assert later_fork["ended_before_window"] > 0
                assert later_fork["example"]["kind"] == "material"
                assert later_fork["example"]["ply"] >= later_proof["fork_policy"]["offset"] + 3
                assert later_fork["example"]["candidate_san"] == "Qh5+"
                assert (
                    later_fork["proofs"] <= 8 and later_fork["roots"] <= 64 * later_fork["selected"]
                )
                assert all(
                    hashlib.sha256(path.read_bytes()).hexdigest() == value
                    for path, value in initial_hashes.items()
                )
                artifact_names = set(recent_planning.glob("opening-public-proof-*.json"))
                assert len(artifact_names) == 4

                # A separate bounded source uses the same real catalog pair for both origins.
                prevention_root = tmp_path / "prevention"
                prevention_planning = prevention_root / ".runtime" / "planning"
                prevention_planning.mkdir(parents=True, mode=0o700)
                prevention_data = prevention_root / ".runtime" / "data"
                prevention_data.mkdir(parents=True, mode=0o700)
                prevention_db_path = prevention_data / "synthetic.sqlite"
                source_connection = real_connect(db_path)
                destination_connection = real_connect(prevention_db_path)
                source_connection.backup(destination_connection)
                destination_connection.close()
                source_connection.close()
                prevention_db_hash = hashlib.sha256(prevention_db_path.read_bytes()).hexdigest()
                cli.setenv("CHESS_DB", str(prevention_db_path))
                prevention_games = []
                for label, fixture in prevention_fixtures.items():
                    game = chess.pgn.Game()
                    game.headers.update(
                        Event="Rated Blitz game",
                        White=f"Synthetic {label}",
                        Black=f"Synthetic peer {label}",
                        Result="1-0",
                        Date="2026.10.01",
                        TimeControl="600+0",
                        WhiteElo="1700",
                        BlackElo="1650",
                    )
                    source_board, node = chess.Board(), game
                    history, recorded = fixture["history"], fixture["recorded"]
                    assert isinstance(history, list) and isinstance(recorded, str)
                    for uci in [*history, recorded]:
                        assert isinstance(uci, str)
                        move = source_board.parse_uci(uci)
                        node = node.add_variation(move)
                        source_board.push(move)
                    prevention_games.append(str(game))
                prevention_content = ("\n\n".join(prevention_games) + "\n\n{" + noise).encode()
                prevention_zstd = subprocess.run(
                    ["/usr/bin/zstd", "-q", "-c"],
                    input=prevention_content,
                    stdout=subprocess.PIPE,
                    check=True,
                ).stdout
                assert len(prevention_zstd) > PREFIX_BYTES
                prevention_prefix = prevention_zstd[:PREFIX_BYTES]

                def prevention_response(request):
                    return httpx.Response(
                        206,
                        headers={
                            "Content-Range": f"bytes 0-{PREFIX_BYTES - 1}/{PREFIX_BYTES * 2}",
                            "Content-Length": str(PREFIX_BYTES),
                            "ETag": '"synthetic-prevention"',
                        },
                        content=prevention_prefix,
                        request=request,
                    )

                with httpx.Client(transport=httpx.MockTransport(prevention_response)) as fake:
                    acquire(prevention_root, "learner", client=fake)
                assert build_recent(prevention_root, "learner")["accepted"] == 3
                from chess_coach.opening_full_history_build import build as build_full_history

                assert build_full_history(prevention_root, "learner")["accepted"] == 3
                cli.setattr(
                    public_prep_sys,
                    "argv",
                    [
                        "opening-profile",
                        "--project-root",
                        str(prevention_root),
                        "--game-id",
                        str(later_games[0][0]),
                        "--position-id",
                        str(later_games[0][1]),
                        "--alternative",
                        "f1c4",
                        "--reference",
                        "recent",
                        "--prepare-public-prevention",
                        "--fork-window",
                        "continuation",
                    ],
                )
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    profile_cli.main()
                prevention = json.loads(output.getvalue())
                assert prevention["version"] == "public-opening-fork-prevention-v1"
                assert prevention["prevention_policy"]["proofs_per_preparation"] == 32
                assert prevention["prevention_policy"]["window"] == "continuation"
                assert prevention["prevention_policy"]["proof_seconds"] == 20
                assert prevention["prevention_policy"]["shared_seconds"] == 30
                assert (
                    prevention["prevention_policy"]["index_sha256"]
                    == hashlib.sha256((prevention_planning / FULL_INDEX).read_bytes()).hexdigest()
                )
                assert (
                    prevention["reference"]["source_sha256"]
                    == hashlib.sha256(prevention_prefix).hexdigest()
                )

                from chess_coach.fact_fingerprint import canonical, digest

                for label, origin in (("played", "pre_existing"), ("alternative", "created")):
                    branch = prevention["branches"][label]
                    expected_games = 2 if label == "played" else 1
                    assert branch["selected"] == branch["eligible"] == expected_games
                    assert branch["origins"][origin]["supported"] == expected_games
                    for coverage in branch["origins"].values():
                        assert (
                            sum(
                                coverage[key]
                                for key in (
                                    "supported",
                                    "unsupported",
                                    "incomplete",
                                    "completed_without_example",
                                    "ended_before_window",
                                )
                            )
                            == branch["selected"]
                        )
                    example = branch["origins"][origin]["example"]
                    assert example["origin"] == (
                        "pre_existing" if origin == "pre_existing" else "created_by_recorded_move"
                    )
                    assert example["window_start"] == 39
                    assert example["window_end"] == example["ply"]
                    assert example["record_ended_in_window"]
                    assert example["board_terminal_at_record_end"] is None
                    assert example["response"]["status"] == "correct"
                    if origin == "pre_existing":
                        assert example["recorded_response_status"] == "unresolved"
                        assert example["alternative_uci"] != example["recorded_uci"]
                    else:
                        assert example["recorded_response_status"] == "not_assessed"
                    fixture = prevention_fixtures[origin]
                    history, recorded = fixture["history"], fixture["recorded"]
                    assert isinstance(history, list) and isinstance(recorded, str)
                    assert example["history_sha256"] == digest(canonical(history))
                    assert example["full_history_sha256"] == digest(canonical([*history, recorded]))
                assert 0 < prevention["branches"]["played"]["preparation_proofs"] <= 32

                # Exhausting the single preparation budget keeps both branches incomplete.
                from copy import deepcopy

                from chess_coach.opening_full_history_locate import locate as locate_full
                from chess_coach.opening_public_prevention import evaluate as evaluate_prevention

                prevention_artifact = next(prevention_planning.glob("opening-public-proof-*.json"))
                saved_binding = json.loads(prevention_artifact.read_text())["payload"]["binding"]
                identity = deepcopy(saved_binding)
                identity["policy"]["prevention"]["proofs_per_preparation"] = 0
                budget_start = time.monotonic()
                limited, _, _ = evaluate_prevention(
                    locate_full(prevention_root, "learner"),
                    identity,
                    budget_start,
                    budget_start + 20,
                )
                for branch in limited.values():
                    assert branch["selected"] > 0 and branch["proof_limit"]
                    assert branch["preparation_proofs"] == 0
                    assert all(
                        coverage["incomplete"] == branch["selected"]
                        for coverage in branch["origins"].values()
                    )
                # The initial operation is a distinct immutable result for the same pair.
                continuation_hash = hashlib.sha256(prevention_artifact.read_bytes()).hexdigest()
                cli.setattr(
                    public_prep_sys,
                    "argv",
                    [*public_prep_sys.argv[:-1], "initial"],
                )
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    profile_cli.main()
                initial_prevention = json.loads(output.getvalue())
                assert initial_prevention["prevention_policy"]["window"] == "initial"
                assert initial_prevention["branches"]["played"]["selected"] == 2
                assert initial_prevention["branches"]["alternative"]["selected"] == 1
                initial_paths = set(prevention_planning.glob("opening-public-proof-*.json")) - {
                    prevention_artifact
                }
                assert len(initial_paths) == 1
                initial_artifact = initial_paths.pop()
                assert initial_artifact.stat().st_mode & 0o777 == 0o400
                initial_hash = hashlib.sha256(initial_artifact.read_bytes()).hexdigest()
                assert (
                    hashlib.sha256(prevention_artifact.read_bytes()).hexdigest()
                    == continuation_hash
                )

                # Replay the same selected source at its actual decision, then at a
                # later legal position to exercise the otherwise unreachable 52 frontier.
                from chess_coach.opening_public_fork_later_history import (
                    positions as fork_positions,
                )
                from chess_coach.opening_recent_select import rows as recent_rows

                full_source = locate_full(prevention_root, "learner")
                history_db = real_connect(
                    full_source[0].as_uri() + "?mode=ro&immutable=1", uri=True
                )
                try:
                    matches, _ = recent_rows(
                        history_db,
                        saved_binding["source"]["parent"],
                        saved_binding["source"]["played"],
                        saved_binding["ply"],
                        saved_binding["control"],
                    )
                    selected_history = next(row for row in matches if row[1] > 52)
                    _, moves, replay_rows, candidates, censored, safe = fork_positions(
                        history_db,
                        selected_history,
                        saved_binding,
                        saved_binding["source"]["played"],
                        time.monotonic() + 20,
                        window="initial",
                    )
                    assert safe and censored and replay_rows[-1][0] == 38
                    assert candidates[0][0] == 3 and candidates[-1][0] == 37
                    assert len(candidates[0][1].move_stack) == 2

                    late_board = chess.Board()
                    for uci in moves[:18]:
                        late_board.push_uci(uci)
                    late_binding = {
                        **saved_binding,
                        "ply": 19,
                        "color": "white",
                        "source": {
                            **saved_binding["source"],
                            "parent": position_key(late_board),
                        },
                    }
                    _, _, replay_rows, candidates, censored, safe = fork_positions(
                        history_db,
                        selected_history,
                        late_binding,
                        moves[18],
                        time.monotonic() + 20,
                        window="initial",
                    )
                    assert safe and censored and replay_rows[-1][0] == 52
                    assert candidates[0][0] == 19 and candidates[-1][0] == 51
                    assert len(candidates[0][1].move_stack) == 18
                finally:
                    history_db.close()
                cli.setenv("CHESS_DB", str(db_path))

                # Direct mate and material-fork certificates are distinct outcomes.
                from chess_coach.opening_public_fork_candidate import inspect as inspect_fork

                recorded_board = chess.Board()
                for san in supported_fork.split()[:18]:
                    recorded_board.push_san(san)
                recorded_move = recorded_board.parse_san("Qh5+")
                recorded_state, recorded_proof = inspect_fork(
                    recorded_board,
                    recorded_move,
                    recorded_move,
                    [],
                    1,
                    {"proofs": 0},
                    time.monotonic() + 30,
                )
                assert recorded_state == "material" and recorded_proof["recorded"]
                mate_board = chess.Board("7k/n7/5KQ1/8/8/8/8/8 w - - 0 1")
                mate_move = mate_board.parse_san("Qg7#")
                mate_state, mate_proof = inspect_fork(
                    mate_board, mate_move, mate_move, [], 1, {"proofs": 0}, time.monotonic() + 30
                )
                assert mate_state == "mate" and mate_proof["kind"] == "immediate_mate"
                assert mate_proof["proof"]["distance_plies"] == 1
                scoped_board = chess.Board()
                scoped_board.push_san("e4")
                scoped_move = scoped_board.parse_san("e5")
                scope_state, scope_proof = inspect_fork(
                    scoped_board,
                    scoped_move,
                    scoped_move,
                    [],
                    2,
                    {"proofs": 0},
                    time.monotonic() + 30,
                )
                assert scope_state == "scope" and scope_proof is None

                # Reopening the profile only reads prepared evidence; it runs no judge.
                import chess_coach.opening_public_fork_candidate as public_fork

                cli.setattr(public_replay, "judge", lambda *_a, **_k: pytest.fail("proof on GET"))
                cli.setattr(public_fork, "fork_proof", lambda *_a, **_k: pytest.fail("fork on GET"))
                shown = cli_profile(recent_root, "learner", *later_games[0], "f1c4", "recent")
                assert shown["public_preparation"]["branches"]["alternative"]["example"]
                assert shown["public_preparation"]["branches"]["played"]["forks"]["example"]
                assert shown["public_preparation"]["legacy_capture"]["alternative"]["example"]
                later_shown = cli_profile(
                    recent_root,
                    "learner",
                    *later_games[0],
                    "f1c4",
                    "recent",
                    fork_window="continuation",
                )
                assert later_shown["public_preparation"]["branches"]["played"]["forks"]["example"]
                full_index.chmod(0o600)
                try:
                    fallback_later = cli_profile(
                        recent_root,
                        "learner",
                        *later_games[0],
                        "f1c4",
                        "recent",
                        fork_window="continuation",
                    )
                    fallback_preparation = fallback_later["public_preparation"]
                    assert (
                        fallback_preparation["version"] == "public-opening-capture-preparation-v1"
                    )
                    assert "forks" not in fallback_preparation["branches"]["played"]
                    assert fallback_preparation["branches"]["alternative"]["example"]
                finally:
                    full_index.chmod(0o400)
                # Prevention profile reads the stored result without any proof work.
                import chess_coach.opening_public_prevention_created as prevention_created
                import chess_coach.opening_public_prevention_existing as prevention_existing

                cli.setattr(
                    prevention_existing,
                    "anchor",
                    lambda *_a, **_k: pytest.fail("prevention anchor on GET"),
                )
                cli.setattr(
                    prevention_created,
                    "scan",
                    lambda *_a, **_k: pytest.fail("prevention scan on GET"),
                )
                fallback_prevention = cli_profile(
                    recent_root,
                    "learner",
                    *later_games[0],
                    "f1c4",
                    "recent",
                    fork_window="continuation",
                    proof_kind="prevention",
                )
                assert (
                    fallback_prevention["public_preparation"]["prevention_status"] == "unavailable"
                )
                assert fallback_prevention["public_preparation"]["version"] == (
                    "public-opening-capture-preparation-v1"
                )
                cli.setenv("CHESS_DB", str(prevention_db_path))
                prevention_shown = cli_profile(
                    prevention_root,
                    "learner",
                    *later_games[0],
                    "f1c4",
                    "recent",
                    fork_window="continuation",
                    proof_kind="prevention",
                )
                assert prevention_shown["public_preparation"]["branches"]["played"]["origins"][
                    "pre_existing"
                ]["example"]
                initial_shown = cli_profile(
                    prevention_root,
                    "learner",
                    *later_games[0],
                    "f1c4",
                    "recent",
                    fork_window="initial",
                    proof_kind="prevention",
                )
                assert (
                    initial_shown["public_preparation"]["prevention_policy"]["window"] == "initial"
                )
                assert (
                    initial_shown["public_preparation"]["branches"]
                    == initial_prevention["branches"]
                )
                assert hashlib.sha256(initial_artifact.read_bytes()).hexdigest() == initial_hash
                assert (
                    hashlib.sha256(prevention_artifact.read_bytes()).hexdigest()
                    == continuation_hash
                )
                prevention_app = create_app(
                    db_path=prevention_db_path,
                    project_root=prevention_root,
                    subject="learner",
                    actor="reviewer",
                    corpus="test",
                    login="fixture",
                    origin="https://coach.invalid",
                )
                prevention_route = (
                    f"/repertoire/games/{later_games[0][0]}/openings/{later_games[0][1]}"
                    "/profile?reference=recent&alternative=f1c4"
                    "&fork_window=continuation&proof_kind=prevention"
                )
                prevention_page = prevention_app.test_client().get(
                    prevention_route,
                    base_url="https://coach.invalid",
                    headers=headers,
                )
                assert prevention_page.status_code == 200
                assert b"Public prevention example" in prevention_page.data
                initial_page = prevention_app.test_client().get(
                    prevention_route.replace("continuation", "initial"),
                    base_url="https://coach.invalid",
                    headers=headers,
                )
                assert initial_page.status_code == 200
                assert b"The initial window" in initial_page.data
                section = prevention_page.data.split(
                    b"<h3>Prepared public knight-fork prevention</h3>", 1
                )[1]
                summary = b"<summary>Source and analysis details</summary>"
                assert summary in section
                assert (
                    prevention["prevention_policy"]["index_sha256"].encode()
                    not in section.split(summary, 1)[0]
                )
                assert (
                    prevention["prevention_policy"]["index_sha256"].encode()
                    in section.split(summary, 1)[1]
                )
                missing_full = prevention_planning / FULL_INDEX
                missing_full.chmod(0o600)
                try:
                    unavailable_prevention = cli_profile(
                        prevention_root,
                        "learner",
                        *later_games[0],
                        "f1c4",
                        "recent",
                        fork_window="continuation",
                        proof_kind="prevention",
                    )
                    assert unavailable_prevention["public_preparation"] is None
                finally:
                    missing_full.chmod(0o400)
                assert (
                    hashlib.sha256(prevention_db_path.read_bytes()).hexdigest()
                    == prevention_db_hash
                )

                # Qualify real recorded defenses from separate standard-start public games.
                protection_root = tmp_path / "public-protection"
                protection_planning = protection_root / ".runtime" / "planning"
                protection_data = protection_root / ".runtime" / "data"
                protection_planning.mkdir(parents=True, mode=0o700)
                protection_data.mkdir(mode=0o700)
                protection_db_path = protection_data / "synthetic.sqlite"
                source_connection = real_connect(db_path)
                destination_connection = real_connect(protection_db_path)
                source_connection.backup(destination_connection)
                destination_connection.close()
                source_connection.close()
                with cli.context() as setup:
                    setup.setattr(sqlite3, "connect", real_connect)
                    protection_db = Database(protection_db_path)
                    black_pgn = (
                        '[Event "Protection fixture"]\n[White "synthetic opponent"]\n'
                        '[Black "learner"]\n[UTCDate "2026.01.02"]\n'
                        '[UTCTime "12:05:00"]\n[TimeControl "600+0"]\n[Result "*"]\n\n'
                        "1. e4 e5 2. Nc3 Nf6 3. d3 Bb4 4. a3 Ba5 *\n"
                    )
                    ingest_pgn(protection_db, black_pgn)
                    black_game = protection_db.connection.execute(
                        "SELECT max(id) FROM games"
                    ).fetchone()[0]
                    black_position = protection_db.connection.execute(
                        "SELECT id FROM positions WHERE game_id=? AND ply=2", (black_game,)
                    ).fetchone()[0]
                    classify_game(protection_db, black_game, version=VERSION, source_url=SOURCE)
                    protection_db.close()
                protection_hash = hashlib.sha256(protection_db_path.read_bytes()).hexdigest()
                histories = (
                    "e4 e5 Nf3 Nc6 Bb5 a6 Ba4",
                    "e4 e5 Bc4 Nc6 Bb5 a6 Ba4",
                    "e4 e5 Nc3 Nf6 d3 Bb4 a3 Ba5",
                    "e4 Nf6 Nc3 e5 d3 Bb4 a3 Ba5",
                )
                protection_text = "\n\n".join(
                    rated_game(index, 700 + index, "600+0", moves=moves)
                    for index, moves in enumerate(histories)
                )
                protection_zstd = subprocess.run(
                    ["/usr/bin/zstd", "-q", "-c"],
                    input=(protection_text + "\n\n{" + noise).encode(),
                    stdout=subprocess.PIPE,
                    check=True,
                ).stdout
                assert len(protection_zstd) > PREFIX_BYTES
                protection_prefix = protection_zstd[:PREFIX_BYTES]

                def protection_response(request):
                    return httpx.Response(
                        206,
                        headers={
                            "Content-Range": f"bytes 0-{PREFIX_BYTES - 1}/{PREFIX_BYTES * 2}",
                            "Content-Length": str(PREFIX_BYTES),
                            "ETag": '"synthetic-piece-protection"',
                        },
                        content=protection_prefix,
                        request=request,
                    )

                with httpx.Client(transport=httpx.MockTransport(protection_response)) as fake:
                    acquire(protection_root, "learner", client=fake)
                assert build_recent(protection_root, "learner")["accepted"] == 4
                cli.setenv("CHESS_DB", str(protection_db_path))
                decisions = (
                    (later_games[0], "f1c4", "white"),
                    ((black_game, black_position), "g8f6", "black"),
                )
                for (game_id, position_id), alternative, color in decisions:
                    absent = cli_profile(
                        protection_root,
                        "learner",
                        game_id,
                        position_id,
                        alternative,
                        "recent",
                        proof_kind="protection",
                    )
                    assert absent["public_preparation"] is None
                    cli.setattr(
                        public_prep_sys,
                        "argv",
                        [
                            "opening-profile",
                            "--project-root",
                            str(protection_root),
                            "--game-id",
                            str(game_id),
                            "--position-id",
                            str(position_id),
                            "--alternative",
                            alternative,
                            "--reference",
                            "recent",
                            "--prepare-public-protection",
                        ],
                    )
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        profile_cli.main()
                    public_protection = json.loads(output.getvalue())
                    assert public_protection["version"] == "public-opening-piece-protection-v1"
                    assert (
                        public_protection["protection_policy"]["verifier"]
                        == "threatened-piece-verifier-v1"
                    )
                    played = public_protection["branches"]["played"]
                    other = public_protection["branches"]["alternative"]
                    assert played["selected"] and other["selected"]
                    assert played["analyzed"] and other["analyzed"]
                    assert played["supported"] and other["supported"]
                    example = played["example"]
                    assert example["proof"]["status"] == "correct"
                    assert example["target"] == ("b5" if color == "white" else "b4")
                    assert example["recorded_san"] == ("Ba4" if color == "white" else "Ba5")
                    assert example["record_hash"]
                    from chess_coach.objective_short_history import history_hash
                    from chess_coach.opening_recent_source import INDEX_NAME as RECENT_INDEX

                    indexed = real_connect(
                        (protection_planning / RECENT_INDEX).as_uri() + "?mode=ro&immutable=1",
                        uri=True,
                    )
                    rows = indexed.execute(
                        "SELECT ply,parent,uci,san FROM moves WHERE game_id=? AND ply<? ORDER BY ply",
                        (example["record"], example["ply"]),
                    ).fetchall()
                    indexed.close()
                    assert example["history_sha256"] == digest(canonical(rows))
                    source_board = chess.Board()
                    for san in histories[0 if color == "white" else 2].split()[:-1]:
                        source_board.push_san(san)
                    assert example["proof"]["history_hash"] == history_hash(source_board)
                    assert (
                        public_protection["reference"]["source_sha256"]
                        == hashlib.sha256(protection_prefix).hexdigest()
                    )
                    shown_protection = cli_profile(
                        protection_root,
                        "learner",
                        game_id,
                        position_id,
                        alternative,
                        "recent",
                        proof_kind="protection",
                    )["public_preparation"]
                    assert shown_protection["branches"] == public_protection["branches"]
                    assert shown_protection["reference"]["license"] == "CC0-1.0"

                # An expired caller deadline interrupts the real verifier rather than judging a move.
                from chess_coach.objective_protection_before import probe as protection_probe
                from chess_coach.objective_protection_judge import judge as protection_judge

                white_board = chess.Board()
                for san in histories[0].split()[:-1]:
                    white_board.push_san(san)
                import chess_coach.material_exchange as material_exchange

                real_recaptures = material_exchange.recaptures
                entered, completed = [], []

                def tracked_recaptures(*args, **kwargs):
                    entered.append(True)
                    value = real_recaptures(*args, **kwargs)
                    completed.append(True)
                    return value

                def expire_protection():
                    if entered:
                        raise TimeoutError("synthetic protection deadline")

                with cli.context() as interruption:
                    interruption.setattr(material_exchange, "recaptures", tracked_recaptures)
                    with pytest.raises(TimeoutError, match="synthetic protection deadline"):
                        protection_judge(
                            white_board,
                            white_board.parse_san("Ba4"),
                            chess.B5,
                            time.monotonic,
                            time.monotonic(),
                            5,
                            {},
                            check=expire_protection,
                        )
                assert entered and not completed
                assert protection_probe(white_board)["targets"]
                import chess_coach.opening_public_protection_replay as public_protection_replay

                with cli.context() as no_proof:
                    no_proof.setattr(
                        public_protection_replay,
                        "probe",
                        lambda *_a, **_k: pytest.fail("proof on GET"),
                    )
                    no_proof.setattr(
                        public_protection_replay,
                        "judge",
                        lambda *_a, **_k: pytest.fail("proof on GET"),
                    )
                    app_protection = create_app(
                        db_path=protection_db_path,
                        project_root=protection_root,
                        subject="learner",
                        actor="reviewer",
                        corpus="test",
                        login="fixture",
                        origin="https://coach.invalid",
                    )
                    for (game_id, position_id), alternative, _color in decisions:
                        read_only = cli_profile(
                            protection_root,
                            "learner",
                            game_id,
                            position_id,
                            alternative,
                            "recent",
                            proof_kind="protection",
                        )
                        assert read_only["public_preparation"]["protection_status"] == "prepared"
                        page = app_protection.test_client().get(
                            f"/repertoire/games/{game_id}/openings/{position_id}/profile",
                            query_string={
                                "reference": "recent",
                                "alternative": alternative,
                                "proof_kind": "protection",
                            },
                            base_url="https://coach.invalid",
                            headers=headers,
                        )
                        assert page.status_code == 200
                        assert b"Public defense example" in page.data
                        assert b"do not establish mistakes" in page.data
                assert (
                    hashlib.sha256(protection_db_path.read_bytes()).hexdigest() == protection_hash
                )
                protection_file = protection_planning / PREFIX_NAME
                original = protection_file.read_bytes()
                protection_file.chmod(0o600)
                try:
                    with protection_file.open("r+b") as stream:
                        stream.write(bytes([original[0] ^ 1]))
                    stale = cli_profile(
                        protection_root,
                        "learner",
                        *later_games[0],
                        "f1c4",
                        "recent",
                        proof_kind="protection",
                    )
                    assert stale["public_preparation"] is None
                finally:
                    with protection_file.open("r+b") as stream:
                        stream.write(original[:1])
                    protection_file.chmod(0o400)
                assert protection_file.read_bytes() == original
                cli.setenv("CHESS_DB", str(db_path))
                profile_app = create_app(
                    db_path=db_path,
                    project_root=recent_root,
                    subject="learner",
                    actor="reviewer",
                    corpus="test",
                    login="fixture",
                    origin="https://coach.invalid",
                )
                profile_client = profile_app.test_client()
                profile_route = (
                    f"/repertoire/games/{later_games[0][0]}/openings/{later_games[0][1]}"
                    "/profile?reference=recent&alternative=f1c4"
                )
                page = profile_client.get(
                    profile_route, base_url="https://coach.invalid", headers=headers
                )
                assert (
                    page.status_code == 200 and b"Prepared public capture observations" in page.data
                )
                assert b"Public source example" in page.data
                assert b"Prepared fork opportunities" in page.data
                assert b"Public fork example" in page.data
                assert b"do not establish a mistake" in page.data
                later_page = profile_client.get(
                    profile_route + "&fork_window=continuation",
                    base_url="https://coach.invalid",
                    headers=headers,
                )
                assert later_page.status_code == 200 and b"Public fork example" in later_page.data
                assert b"Full-history index" in later_page.data
                import copy

                partial = copy.deepcopy(shown["public_preparation"])
                partial["branches"]["played"]["analyzed"] = 0
                with cli.context() as fallback_view:
                    fallback_view.setattr(
                        profile_web, "prepared_proof", lambda *_args, **_kwargs: partial
                    )
                    page = profile_client.get(
                        profile_route, base_url="https://coach.invalid", headers=headers
                    )
                    assert b"Earlier capture-only preparation" in page.data
                    assert b"Public capture example" in page.data
                assert set(recent_planning.glob("opening-public-proof-*.json")) == artifact_names

                # A changed source prefix invalidates the prepared result, without replacement.
                prefix_path = recent_planning / PREFIX_NAME
                original_prefix = prefix_path.read_bytes()
                prefix_path.chmod(0o600)
                try:
                    with prefix_path.open("r+b") as stream:
                        stream.write(bytes([original_prefix[0] ^ 1]))
                    unavailable = cli_profile(
                        recent_root, "learner", *later_games[0], "f1c4", "recent"
                    )
                    assert unavailable["public_preparation"] is None
                finally:
                    with prefix_path.open("r+b") as stream:
                        stream.write(original_prefix[:1])
                    prefix_path.chmod(0o400)
                assert prefix_path.read_bytes() == original_prefix
                assert set(recent_planning.glob("opening-public-proof-*.json")) == artifact_names
            assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before

            # Two independently identified original games share the actual
            # catalog branch and contain current detector-backed fork misses.
            from chess_coach import cli as nomination_cli
            from chess_coach.evidence_review import review_evidence
            from chess_coach.fork_detector import process_decision
            from chess_coach.opening_decision import inspect as inspect_opening
            from chess_coach.opening_explore import explore as explore_opening
            from chess_coach.opening_explore_view import report as exploration_report
            from chess_coach.opening_public_proof import prepare as prepare_fork_proof
            from chess_coach.pipeline_config import PipelineConfig
            from chess_coach.pipeline_inputs import engine_identity, game_input
            from chess_coach.pipeline_work import run_analysis

            class NominationEngine:
                def __init__(self):
                    self.id = {"name": "synthetic fork fixture"}
                    self.options = {}

                def configure(self, _settings):
                    pass

                def quit(self):
                    pass

                def analyse(self, board, limit, multipv, root_moves=None):
                    if len(board.move_stack) == 22:
                        pv = "d1g4 g8e7" if root_moves else "d1h5 f7g7 h5h3 g8e7"
                        score = 0 if root_moves else 300
                        moves = [chess.Move.from_uci(move) for move in pv.split()]
                    else:
                        move = root_moves[0] if root_moves else next(iter(board.legal_moves))
                        replay = board.copy()
                        replay.push(move)
                        moves = [move]
                        if not replay.is_game_over():
                            moves.append(next(iter(replay.legal_moves)))
                        score = 0
                    return [
                        {
                            "pv": moves,
                            "score": chess.engine.PovScore(chess.engine.Cp(score), board.turn),
                            "nodes": 100,
                            "depth": 5,
                        }
                    ]

            nomination_path = data / "nomination.sqlite"
            nomination_db = Database(nomination_path)
            nomination_db.initialize()
            import_snapshot(nomination_db)
            evidence_ids, fork_positions = [], []
            with patch.context() as own_engine:
                own_engine.setattr(
                    chess.engine.SimpleEngine, "popen_uci", lambda *_args: NominationEngine()
                )
                for index in range(3):
                    original = chess.pgn.Game()
                    original.headers.update(
                        White="learner",
                        Black=f"fork-opponent-{index}",
                        Result="*",
                        TimeControl="1800+0",
                        UTCDate="2026.01.02",
                        UTCTime=f"12:02:0{index}",
                    )
                    board, node = original.board(), original
                    for san in nomination_fork.split():
                        move = board.parse_san(san)
                        node = node.add_variation(move)
                        board.push(move)
                    ingest_pgn(nomination_db, str(original))
                    game_id = nomination_db.connection.execute(
                        "SELECT MAX(id) FROM games"
                    ).fetchone()[0]
                    classify_game(nomination_db, game_id, version=VERSION, source_url=SOURCE)
                    config = PipelineConfig(
                        learner="learner", engine_path=sys.executable, nodes=100, deep_enabled=False
                    )
                    analysis = run_analysis(
                        nomination_db,
                        game_id,
                        game_input(nomination_db, game_id),
                        config,
                        engine_identity(sys.executable),
                    )
                    assert analysis["status"] == "complete"
                    fork_position = nomination_db.connection.execute(
                        "SELECT id FROM positions WHERE game_id=? AND ply=23", (game_id,)
                    ).fetchone()[0]
                    fork_positions.append(fork_position)
            nomination_db.connection.commit()

            # Three separate owned games have an actual central pawn-capture
            # decision after the repeated branch; each uses a current same-search
            # purpose comparison rather than a synthesized style conclusion.
            from chess_coach.style_history_lines import history_safe

            def nomination_center(_db, snapshot, _config, _deadline):
                board, position = snapshot["board"], snapshot["position"]
                roots = [chess.Move.from_uci(position["uci"]), board.parse_san("d3")]
                raw = []
                for root in roots:
                    replay, pv = board.copy(), [root]
                    replay.push(root)
                    for _ in range(3):
                        move = next(
                            move
                            for move in replay.legal_moves
                            if not move.promotion and history_safe(_after(replay, move))
                        )
                        pv.append(move)
                        replay.push(move)
                    raw.append(
                        {
                            "pv": pv,
                            "score": chess.engine.PovScore(chess.engine.Cp(0), board.turn),
                            "nodes": 500,
                            "depth": 5,
                            "time": 0.05,
                        }
                    )
                lines, invalid = native(position, board, raw)
                assert not invalid
                return (
                    "complete",
                    "comparable",
                    {
                        "scout": {"lines": lines},
                        "final": {"lines": lines, "roots": [move.uci() for move in roots]},
                        "engine": {},
                        "runtime_engine": {},
                    },
                )

            def _after(board, move):
                result = board.copy()
                result.push(move)
                return result

            with patch.context() as center_engine:
                center_engine.setattr(purpose_worker, "execute", nomination_center)
                for index, position in enumerate(fork_positions):
                    game_id = nomination_db.connection.execute(
                        "SELECT game_id FROM positions WHERE id=?", (position,)
                    ).fetchone()[0]
                    center_id = nomination_db.connection.execute(
                        "SELECT id FROM positions WHERE game_id=? AND ply=13", (game_id,)
                    ).fetchone()[0]
                    request_id = create(
                        nomination_db, center_id, "learner", engine_path=sys.executable
                    )["request_id"]
                    assert (
                        purpose_worker.run(nomination_db, request_id, "learner")["status"]
                        == "complete"
                    )
                    cycle = nomination_db.connection.execute(
                        "INSERT INTO style_schedule_cycles(learner_key,sequence,coverage_json) VALUES(?,?,?)",
                        (
                            learner_key("learner"),
                            501 + 4 * index,
                            json.dumps(
                                {
                                    "early_center_policy": "early-center-v1",
                                    "early_center_targeted": True,
                                }
                            ),
                        ),
                    ).lastrowid
                    nomination_db.connection.execute(
                        "INSERT INTO style_schedule_slots(cycle_id,kind,game_id,position_id,status,detail,request_id) VALUES(?,?,?,?,?,?,?)",
                        (cycle, "control", game_id, center_id, "complete", "fixture", request_id),
                    )
                    nomination_db.connection.commit()
            sparse = exploration_report(
                nomination_db, recent_root, "learner", fork=True, revision=True
            )
            assert sparse["fork_nomination"]["reason"] == "fewer_than_two_independent_miss_games"
            assert sparse["revision_judgments"]["reason"] == "current_fork_nomination_unavailable"
            for fork_position in fork_positions[:2]:
                observed = process_decision(nomination_db, fork_position, "learner")
                assert observed["outcome"] == "failure"
                evidence_ids.append(observed["evidence_ids"][0])
            exploration = explore_opening(nomination_db, "learner")
            assert exploration["branch"]["exemplar"]["ply"] == 5
            exemplar = exploration["branch"]["exemplar"]
            selected = inspect_opening(
                nomination_db, exemplar["game_id"], exemplar["position_id"], "learner"
            )
            alternative = selected["catalog"]["items"][0]["uci"]

            missing = exploration_report(nomination_db, recent_root, "learner", fork=True)
            assert missing["fork_nomination"]["reason"] == "current_public_fork_unavailable"
            source = prepare_fork_proof(
                nomination_db,
                recent_root,
                "learner",
                exemplar["game_id"],
                exemplar["position_id"],
                alternative,
                forks=True,
            )
            assert source["branches"]["played"]["forks"]["example"]["kind"] == "material"
            assert source["branches"]["played"]["forks"]["censored"] == 1

            # Coverage belongs to the selected fork, not the capture envelope.
            from copy import deepcopy

            from chess_coach.opening_branch_target_coverage import complete as branch_complete

            coverage_case = deepcopy(source)
            root_coverage = coverage_case["branches"]["played"]
            root_coverage.update(
                status="prepared",
                selected=1,
                analyzed=1,
                incomplete=0,
                unsupported=0,
                censored=0,
                more_eligible=False,
                unknown_context=0,
            )
            coverage_case["sample"]["truncated"] = False
            fork_coverage = root_coverage["forks"]
            fork_coverage.update(
                selected=1,
                attempted=1,
                analyzed=1,
                interrupted=False,
                unsupported=0,
                incomplete=0,
                more_eligible=False,
                unknown_context=0,
            )
            assert fork_coverage["censored"] == 1
            assert not branch_complete(coverage_case, {}, "fork", "initial", "played")
            fork_coverage["censored"] = 0
            assert branch_complete(coverage_case, {}, "fork", "initial", "played")

            import chess_coach.opening_fork_nomination_owned as legacy_owned
            from chess_coach.opening_queue_budget import BrowserBudget
            from chess_coach.opening_recommendation_snapshot import _observation

            legacy_games = [
                item
                for item in exploration["branch"]["games"]
                if item["played_uci"] == exemplar["played_uci"]
            ]
            legacy_items = legacy_owned.observations(
                nomination_db, "learner", legacy_games, BrowserBudget(nomination_db)
            )
            assert legacy_items is not None

            def no_second_evidence_scan(*_args, **_kwargs):
                pytest.fail("combined report repeated the legacy evidence scan")

            with patch.context() as combined:
                combined.setattr(legacy_owned, "evidence", no_second_evidence_scan)
                general = exploration_report(nomination_db, recent_root, "learner", fork=True)
            assert [_observation(item) for item in general["fork_nomination"]["observations"]] == [
                _observation(item) for item in legacy_items
            ]
            fork_target = next(
                item
                for item in general["branch_targets"]["owned"]["targets"]
                if (item["skill"], item["operation"]) == ("fork", "execute")
            )
            assert fork_target["miss_games"] >= 2
            assert fork_target["status"] in {"reviewed", "provisional"}
            assert fork_target["public"]["status"] in {"matched", "provisional_match"}
            from chess_coach.opening_revision_material import worked as worked_material

            fork_hit = next(
                hit for hit in fork_target["public"]["families"] if hit["family"] == "fork"
            )
            raw_fork, _ = general["_target_session"].read("fork", fork_hit["window"])
            assert (
                raw_fork is not None
                and "reference" not in raw_fork
                and "fork_policy" not in raw_fork
            )
            checked_fork = worked_material(
                general["_target_session"], fork_target, fork_hit, "played"
            )
            assert checked_fork and checked_fork["kind"] == "fork" and checked_fork["targets"]

            # The independent center observations and public windows support
            # the played branch in one pair; a different candidate has its
            # own material fork certificate in the same source-bound decision.
            revision_decision = {**exemplar, "color": exploration["branch"]["color"]}
            revision_choices = {item["uci"]: item for item in selected["catalog"]["items"]}
            fitted = later_assess(
                nomination_db,
                recent_root,
                "learner",
                revision_decision,
                revision_choices["f3e5"],
                source="recent",
            )
            assert fitted["owned"]["branches"][exemplar["played_uci"]]["games"] == 3
            assert fitted["recommended"] == exemplar["played_uci"]
            alternate_fork = prepare_fork_proof(
                nomination_db,
                recent_root,
                "learner",
                exemplar["game_id"],
                exemplar["position_id"],
                "b1c3",
                forks=True,
            )
            assert (
                alternate_fork["branches"]["alternative"]["forks"]["example"]["kind"] == "material"
            )

            # Persist synthetic full-root measurements through the native
            # collector and source-bound artifact format; the judgments are
            # computed by the production readers and admission rules.
            import chess_coach.opening_queue_artifact as revision_artifact
            import chess_coach.opening_queue_binding as revision_binding
            from chess_coach.opening_measure_prepare import _envelope as revision_envelope
            from chess_coach.opening_measure_reference import ReferenceIterations
            from chess_coach.opening_queue_location import location as revision_location
            from chess_coach.opening_queue_proof import complete as reference_complete

            patch.setattr(revision_binding, "ENGINE", sys.executable)
            directory, database_key = revision_location(nomination_db, recent_root, "learner")
            for choice_move in ("f3e5", "b1c3", "b2b4"):
                _, binding, config, position = revision_binding.snapshot(
                    nomination_db,
                    database_key,
                    "learner",
                    exemplar["game_id"],
                    exemplar["position_id"],
                    choice_move,
                )
                board = position["board"]
                roots = sorted(
                    board.legal_moves, key=lambda move: (move.uci() == "b2b4", move.uci())
                )
                iteration = ReferenceIterations(board, position["position"], roots, (1, 64, 3))
                for rank_number, root in enumerate(roots, 1):
                    replay, pv = board.copy(), [root]
                    replay.push(root)
                    for _ in range(2):
                        following = next(
                            move
                            for move in replay.legal_moves
                            if not move.promotion and history_safe(_after(replay, move))
                        )
                        pv.append(following)
                        replay.push(following)
                    iteration.add(
                        {
                            "multipv": rank_number,
                            "depth": 5,
                            "pv": pv,
                            "score": chess.engine.PovScore(
                                chess.engine.Cp(-100 if root.uci() == "b2b4" else 0), board.turn
                            ),
                            "nodes": 10000,
                            "time": 0.1,
                        }
                    )
                outcome = {
                    "status": "complete",
                    "policy": "all-legal-roots-v2",
                    "lines": [{"rank": item["rank"], **item["line"]} for item in iteration.best],
                    "work": {
                        "nodes": 10000,
                        "time_seconds": 0.1,
                        "node_limit_exceeded": False,
                        "requested_nodes": 180000,
                    },
                    "retained_depth": 5,
                    "effective_multipv": len(roots),
                    "multipv_max": len(roots),
                }
                assert reference_complete(outcome, binding, board, reference=True)
                request = revision_binding.request(database_key, binding, config)
                artifact = revision_artifact.path(directory, request)
                artifact.write_text(json.dumps(revision_envelope(binding, config, outcome)))
                artifact.chmod(0o600)

            # A valid earlier two-root rehearsal remains readable but cannot
            # establish an all-root reference for the new judgment.
            _, binding, config, position = revision_binding.snapshot(
                nomination_db,
                database_key,
                "learner",
                exemplar["game_id"],
                exemplar["position_id"],
                "f1b5",
            )
            previous_config = revision_binding.legacy_config(config)
            previous = {
                "status": "complete",
                "work": outcome["work"],
                "lines": [
                    line for line in outcome["lines"] if line["root_move"] in {"f1c4", "f1b5"}
                ],
            }
            assert reference_complete(previous, binding, position["board"])
            request = revision_binding.request(database_key, binding, previous_config)
            artifact = revision_artifact.path(directory, request)
            artifact.write_text(json.dumps(revision_envelope(binding, previous_config, previous)))
            artifact.chmod(0o600)
            from chess_coach.opening_explore_alternatives import describe as describe_alternatives
            from chess_coach.opening_queue_view import statuses as comparison_statuses

            comparisons = comparison_statuses(nomination_db, recent_root, "learner", exemplar)
            existing = {
                item["choice"]["uci"]: item for item in describe_alternatives(exemplar, comparisons)
            }
            assert existing["f1b5"]["status"] == "complete" and existing["f1b5"]["ready"]

            # Unrelated ambiguous history must not exhaust the selected-game scan.
            from chess_coach.recurrence_sources import evidence as recurrence_evidence

            ambient = chess.pgn.Game()
            ambient.headers.update(
                White="learner",
                Black="ambient-opponent",
                Result="*",
                UTCDate="2026.01.02",
                UTCTime="12:03:00",
                TimeControl="1800+0",
            )
            ambient_node = ambient.add_variation(chess.Move.from_uci("d2d4"))
            ambient_node.add_variation(chess.Move.from_uci("d7d5"))
            ingest_pgn(nomination_db, str(ambient))
            ambient_position = nomination_db.connection.execute(
                "SELECT id FROM positions WHERE game_id=(SELECT MAX(id) FROM games) AND ply=1"
            ).fetchone()[0]
            nomination_db.connection.executemany(
                "INSERT INTO evidence_mappings(position_id,skill,operation,outcome,confidence,subject) "
                "VALUES(?,'fork','execute','ambiguous',0,'learner')",
                [(ambient_position,)] * 301,
            )
            nomination_db.connection.commit()
            global_rows, truncated = recurrence_evidence(
                nomination_db, "learner", "fork", "execute", (1 << 63) - 1
            )
            assert truncated and len(global_rows) == 300
            # Give the selected course a distinct licensed broadcast continuation.
            broadcast = recent_planning / SOURCE_NAME
            broadcast.write_bytes(b"synthetic selected revision archive")
            public_game = rated_game(0, 501, "1800+0", moves=fork_alternative)
            with patch.context() as broadcast_source:
                broadcast_source.setattr(reference_source, "SOURCE_BYTES", broadcast.stat().st_size)
                broadcast_source.setattr(
                    reference_source,
                    "SOURCE_SHA256",
                    hashlib.sha256(broadcast.read_bytes()).hexdigest(),
                )
                broadcast_source.setattr(
                    reference_source, "_decode", lambda _file: (public_game.encode(), False)
                )
                assert build_previous(recent_root, "learner")["accepted"] == 1
            # Prepare the existing proof-free owned projection before the read boundary.
            from chess_coach.style_projection_prepare import prepare as prepare_style_projection

            prepared_style = prepare_style_projection(
                recent_root, "learner", database=nomination_path
            )
            assert prepared_style["profile"]["early_center"]["observations"]
            nomination_hash = hashlib.sha256(nomination_path.read_bytes()).hexdigest()
            with patch.context() as checked_read:
                import chess_coach.opening_fit_later_owned as later_owned

                checked_read.setattr(
                    later_owned, "style_report", lambda *_a, **_k: pytest.fail("style proof on GET")
                )
                checked_read.setenv("CHESS_DB", str(nomination_path))
                checked_read.setenv("CHESS_SUBJECT", "learner")
                checked_read.delenv("CHESS_SCHEMA_COMPAT", raising=False)
                checked_read.setattr(
                    public_fork, "fork_proof", lambda *_a, **_k: pytest.fail("proof on GET")
                )
                checked_read.setattr(
                    public_replay, "judge", lambda *_a, **_k: pytest.fail("judge on GET")
                )
                checked_read.setattr(
                    sys,
                    "argv",
                    [
                        "chess-coach",
                        "--db",
                        str(nomination_path),
                        "repertoire",
                        "--learner",
                        "learner",
                        "--project-root",
                        str(recent_root),
                        "--fork-nominations",
                    ],
                )
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    nomination_cli.main()
                joined = json.loads(output.getvalue())["nomination"]
                assert joined["status"] == "provisional" and joined["miss_games"] == 2
                checked_read.setattr(
                    sys,
                    "argv",
                    [
                        "chess-coach",
                        "--db",
                        str(nomination_path),
                        "repertoire",
                        "--learner",
                        "learner",
                        "--project-root",
                        str(recent_root),
                        "--revision-judgments",
                    ],
                )
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    nomination_cli.main()
                revision = json.loads(output.getvalue())["judgments"]
                assert revision["status"] == "checked", revision.get("reason", "unknown")
                assert revision["fit"]["winner"] == exemplar["played_uci"]
                assert revision["development"]["winner"] == "b1c3"
                assert revision["development"]["provisional"] is True
                assert revision["fit"]["scope"] == "checked_pairs_only"
                assert revision["reference_role"] == "not_an_alternative_experiment"
                reference_fork = next(
                    item
                    for item in revision["reference_targets"]
                    if item["skill"] == "fork" and item["material"]
                )
                assert reference_fork["material"]["targets"] and reference_fork["material"]["reply"]
                revisions = {row["choice"]["uci"]: row for row in revision["alternatives"]}
                worked = revisions["b1c3"]["development"]
                assert worked["basis"] == "verified_targeted_experiment"
                assert worked["comparative_value"] == "unknown"
                assert worked["targets"][worked["selected_indices"][0]]["material"]["targets"]
                from chess_coach.opening_revision_priority import choose

                supported = dict(reference_fork, priority=1)
                unknown = {
                    "skill": "relative_pin",
                    "operation": "prevent",
                    "origin": "existing",
                    "subtype": None,
                    "priority": 0,
                    "status": "unknown",
                    "review": "insufficient",
                    "miss_games": 0,
                    "material": None,
                }
                assert choose([supported, unknown])["reason"] == "higher_priority_unavailable"
                same_priority = dict(unknown, priority=1)
                reduced = choose([supported, same_priority])
                assert (
                    reduced["selected_indices"] == [0]
                    and reduced["targets"][1]["status"] == "unknown"
                )
                # A reducer control uses the same real target for two hypothetical
                # eligible alternatives; it does not claim a second source proof.
                from chess_coach.opening_revision_rank import selected as select_experiments

                control_a = dict(revisions["b1c3"])
                control_b = dict(revisions["b1c3"])
                control_b["choice"] = revisions["f3e5"]["choice"]
                control_b["admission"] = revisions["f3e5"]["admission"]
                control_b["development"] = dict(
                    control_b["development"], selection=control_b["choice"]["uci"]
                )
                tied = select_experiments([control_a, control_b], "development")
                assert tied["tie"] and tied["winner"] is None
                assert revisions["f3e5"]["admission"]["status"] == "eligible"
                assert (
                    revisions["f3e5"]["preparation"]["version"]
                    == "opening-preparation-inventory-v1"
                )
                first_history = revisions["f3e5"]["preparation"]["history"]
                second_history = revisions["b1c3"]["preparation"]["history"]
                assert first_history["checked_games"] >= 1
                assert first_history["sample_binding"] == second_history["sample_binding"]
                assert first_history["branches"]["alternative"]["plies"] > 0
                from chess_coach.opening_revision_burden import burden

                assert burden(revisions["f3e5"], revisions["b1c3"], None) is None
                assert burden(revisions["b1c3"], revisions["b1c3"], "lower_not_seen_edges") is None
                assert revision["owned_style"]["branches"][exemplar["played_uci"]]["games"] == 3
                assert revision["public_style"]["f3e5"]["available"] == 0
                assert revisions["b1c3"]["development"]["status"] == "provisional"
                assert revisions["b2b4"]["admission"]["status"] == "rejected"
                assert revisions["f1b5"]["admission"]["reason"] == "all_root_reference_unavailable"
                nomination_app = create_app(
                    db_path=nomination_path,
                    project_root=recent_root,
                    subject="learner",
                    actor="reviewer",
                    corpus="test",
                    login="fixture",
                    origin="https://coach.invalid",
                )
                page = nomination_app.test_client().get(
                    "/repertoire/explore?fork_nomination=1",
                    base_url="https://coach.invalid",
                    headers=headers,
                )
                assert page.status_code == 200 and b"2 independently identified games" in page.data
                assert b"provisional pattern" in page.data and b"CC0-1.0" in page.data
                assert b"<summary>Source coverage</summary>" in page.data
                assert b"nominal time control was 1800+0" in page.data
                assert b"censored: 1" in page.data
                assert b"Public coverage is limited or unknown" in page.data
                assert b"do not establish that the opening caused" in page.data
                revision_page = nomination_app.test_client().get(
                    "/repertoire/explore?fork_nomination=revision",
                    base_url="https://coach.invalid",
                    headers=headers,
                )
                assert revision_page.status_code == 200
                assert b"Compare revision possibilities" in revision_page.data
                assert b"Fit-eligible choices" in revision_page.data
                assert b"Development-eligible choices" in revision_page.data
                assert b"not a global ranking" in revision_page.data
                assert b"provisional learning experiment" in revision_page.data

                # Restore actual file-backed readers for the selected course;
                # the earlier first-turn fixture uses an in-memory index.
                import chess_coach.opening_fit_later_index as actual_later_index
                import chess_coach.opening_full_history_locate as actual_full_index

                checked_read.setattr(sqlite3, "connect", real_connect)
                checked_read.setattr(coursepublic, "planning", real_course_planning)
                checked_read.setattr(coursepublic, "_identity", real_course_identity)
                checked_read.setattr(coursepublic, "_private_file", real_course_private)
                checked_read.setattr(actual_later_index, "_identity", real_course_identity)
                checked_read.setattr(actual_later_index, "_private_file", real_course_private)
                checked_read.setattr(actual_full_index, "_identity", real_course_identity)
                checked_read.setattr(actual_full_index, "_private_file", real_course_private)

                # The selected recommendation is a new immutable version of
                # the normal course, preserving the prior preview and PGN.
                # An expired acquisition slice must not replace the outer deadline.
                from types import SimpleNamespace

                import chess_coach.opening_revision_output as revision_output
                import chess_coach.opening_revision_style as revision_style
                import chess_coach.ops_opening_profile as selected_cli
                import chess_coach.style_projection_read as projection_reader
                import chess_coach.web_opening_course as selected_web
                from chess_coach.opening_recommendation_preview import (
                    legacy as legacy_recommendation,
                )
                from chess_coach.opening_recommendation_preview import (
                    preview as recommendation_preview,
                )
                from chess_coach.opening_recommendation_roles import (
                    version as recommendation_version,
                )
                from chess_coach.opening_revision_course import preview as legacy_preview
                from chess_coach.opening_revision_roles import three_roles as direct_roles
                from chess_coach.opening_study_course import build as build_study
                from chess_coach.opening_study_current import admitted as admitted_study
                from chess_coach.opening_study_source import fingerprint as source_fingerprint

                acquired = []
                bounded_report = {"_budget": SimpleNamespace(expires=130.0)}

                def unavailable_projection(_root, _learner, *, database, deadline):
                    acquired.append(deadline)
                    return None

                with checked_read.context() as temporal:
                    temporal.setattr(
                        revision_style, "time", SimpleNamespace(monotonic=lambda: 100.0)
                    )
                    temporal.setattr(revision_style, "projection_read", unavailable_projection)
                    revision_style.inputs(
                        nomination_db, recent_root, "learner", bounded_report, {}, [], None
                    )
                    assert acquired == [112.0]
                    assert bounded_report["_style_confirmation"] == (130.0, None)
                    temporal.setattr(projection_reader, "read", unavailable_projection)
                    temporal.setitem(sys.modules, "time", SimpleNamespace(monotonic=lambda: 113.0))
                    revision_output._style_current(
                        nomination_db, recent_root, "learner", bounded_report
                    )
                    assert acquired[-1] == 130.0
                    temporal.setitem(sys.modules, "time", SimpleNamespace(monotonic=lambda: 130.0))
                    with pytest.raises(ValueError, match="deadline"):
                        revision_output._style_current(
                            nomination_db, recent_root, "learner", bounded_report
                        )

                # The actual reader independently limits each read to twelve seconds.
                deadlines = []

                def capture_deadline(_db, _learner, budget):
                    deadlines.append(budget.deadline)
                    raise ValueError("bounded synthetic read")

                with checked_read.context() as per_read:
                    per_read.setattr(
                        projection_reader, "time", SimpleNamespace(monotonic=lambda: 113.0)
                    )
                    per_read.setattr(projection_reader, "planning", lambda *_args: (None, None))
                    per_read.setattr(
                        projection_reader,
                        "private_database",
                        lambda *_args, **_kwargs: nullcontext(nomination_db),
                    )
                    per_read.setattr(projection_reader, "capture", capture_deadline)
                    assert projection_reader.read(recent_root, "learner", deadline=130.0) is None
                    assert projection_reader.read(recent_root, "learner", deadline=120.0) is None
                    assert deadlines == [125.0, 120.0]

                game_id, decision_id = exemplar["game_id"], exemplar["position_id"]
                legacy = legacy_preview(
                    nomination_db, recent_root, "learner", game_id, decision_id, "b1c3"
                )
                assert legacy["public_status"] == "available"
                old_recommendation = legacy_recommendation(
                    nomination_db, recent_root, "learner", game_id, decision_id, "b1c3"
                )
                direct_course = direct_roles(legacy)
                selected_course = recommendation_preview(
                    nomination_db,
                    recent_root,
                    "learner",
                    game_id,
                    decision_id,
                    "b1c3",
                    with_identity=True,
                )
                from chess_coach.opening_recommendation_handoff import convert as selected_handoff

                handoff_course = selected_handoff(selected_course)
                assert handoff_course["schema"] == "opening-revision-course-v5"
                assert handoff_course["source_version"] == selected_course["version"]
                assert handoff_course["version"] != selected_course["version"]
                assert handoff_course["chapters"][1:] == selected_course["chapters"][1:]
                handoff_judgments = handoff_course["rationale"]["judgments"]
                assert handoff_course["rationale"]["selected"] == "b1c3"
                assert handoff_judgments["fit"]["winner"] == exemplar["played_uci"]
                assert handoff_judgments["development"]["winner"] == "b1c3"
                assert handoff_judgments["development"]["provisional"]
                assert handoff_judgments["reference_role"] == "not_an_alternative_experiment"
                handoff_rows = {
                    row["choice"]["uci"]: row for row in handoff_judgments["alternatives"]
                }
                assert handoff_rows["b1c3"]["admission"]["status"] == "eligible"
                assert handoff_rows["b1c3"]["development"]["comparative_value"] == "unknown"
                assert any(
                    target["skill"] == "fork" and target.get("material")
                    for target in handoff_judgments["reference_targets"]
                )
                assert (
                    "Public example after the recorded branch"
                    in handoff_course["chapters"][0]["pgn"]
                )
                assert (
                    "Public example after the selected alternative"
                    in handoff_course["chapters"][0]["pgn"]
                )
                assert "unseen edges" in handoff_course["chapters"][0]["pgn"]
                assert old_recommendation["schema"] == "opening-revision-course-v2"
                assert selected_course["schema"] == "opening-revision-course-v4"
                assert selected_course["source_version"] == old_recommendation["version"]
                assert (
                    selected_course["version"] != old_recommendation["version"] != legacy["version"]
                )
                assert [chapter["kind"] for chapter in selected_course["chapters"]] == [
                    "explanation",
                    "owned",
                    "public",
                ]
                assert selected_course["chapters"][1] == legacy["chapters"][0]
                assert "ungraded" in selected_course["chapters"][2]["pgn"]
                assert "CC BY-SA 4.0" in selected_course["chapters"][2]["pgn"]
                assert (
                    build_study(
                        direct_course, direct_course["version"], game_id, decision_id, "b1c3"
                    )["course"]["preview_version"]
                    == direct_course["version"]
                )
                mixed = {**selected_course, "chapters": list(reversed(selected_course["chapters"]))}
                mixed["version"] = recommendation_version(
                    mixed["source_version"], mixed["chapters"], mixed["rationale"]
                )
                with pytest.raises(ValueError):
                    build_study(mixed, mixed["version"], game_id, decision_id, "b1c3")
                assert selected_course["rationale"]["selected"] == "b1c3"
                assert selected_course["rationale"]["judgments"]["development"]["provisional"]
                assert "Selected by the learner" in selected_course["chapters"][0]["pgn"]
                assert (
                    "Public example after the recorded branch"
                    in selected_course["chapters"][0]["pgn"]
                )
                assert (
                    "Public example after the selected alternative"
                    in selected_course["chapters"][0]["pgn"]
                )
                assert "CC0-1.0" in selected_course["chapters"][0]["pgn"]
                with pytest.raises(ValueError):
                    recommendation_preview(
                        nomination_db, recent_root, "learner", game_id, decision_id, "b2b4"
                    )
                from chess_coach.opening_recommendation_handoff import preview as handoff_preview

                with pytest.raises(ValueError):
                    handoff_preview(
                        nomination_db, recent_root, "learner", game_id, decision_id, "b2b4"
                    )
                checked_read.setattr(
                    sys,
                    "argv",
                    [
                        "opening-profile",
                        "--project-root",
                        str(recent_root),
                        "--game-id",
                        str(game_id),
                        "--position-id",
                        str(decision_id),
                        "--alternative",
                        "b1c3",
                        "--recommendation-course",
                    ],
                )
                import chess_coach.opening_public_proof_window as proof_window

                checked_read.setattr(
                    proof_window,
                    "evaluate",
                    lambda *_a, **_k: pytest.fail("proof dispatch during handoff read"),
                )
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    selected_cli.main()
                cli_handoff = json.loads(output.getvalue())
                assert cli_handoff["version"] == handoff_course["version"]
                assert cli_handoff["rationale"] == handoff_course["rationale"]
                assert not any(key.startswith("_") for key in cli_handoff)
                import chess_coach.opening_recommendation_cli as handoff_cli

                with checked_read.context() as oversized_cli:
                    oversized_cli.setattr(handoff_cli, "MAX_BYTES", 1)
                    with pytest.raises(SystemExit, match="Opening profile unavailable"):
                        selected_cli.main()
                checked_read.setattr(selected_web, "record", lambda *_args, **_kwargs: None)
                selected_path = f"/repertoire/games/{game_id}/openings/{decision_id}/experiment/b1c3/course?recommendation=1"
                selected_client = nomination_app.test_client()
                assert (
                    nomination_app.test_client()
                    .get(selected_path, base_url="https://coach.invalid")
                    .status_code
                    == 403
                )
                selected_page = selected_client.get(
                    selected_path, base_url="https://coach.invalid", headers=headers
                )
                assert (
                    selected_page.status_code == 200
                    and b"Why this line is available" in selected_page.data
                )
                assert b"provisional developmental evidence" in selected_page.data
                assert b"Public example after the selected alternative" in selected_page.data
                assert b"1. Why study this position" in selected_page.data
                assert b"2. Your worked comparison" in selected_page.data
                assert b"3. Public continuation" in selected_page.data
                handoff_download = selected_client.get(
                    selected_path + "&download=1&version=" + handoff_course["version"],
                    base_url="https://coach.invalid",
                    headers=headers,
                )
                assert handoff_download.status_code == 200
                assert handoff_download.get_data(as_text=True) == (
                    "\n\n".join(chapter["pgn"] for chapter in handoff_course["chapters"]) + "\n"
                )
                assert (
                    build_study(
                        handoff_course, handoff_course["version"], game_id, decision_id, "b1c3"
                    )["course"]["preview_version"]
                    == handoff_course["version"]
                )
                import chess_coach.opening_recommendation_web as handoff_web

                with checked_read.context() as oversized:
                    oversized.setattr(handoff_web, "MAX_BYTES", 1)
                    assert (
                        selected_client.get(
                            selected_path, base_url="https://coach.invalid", headers=headers
                        ).status_code
                        == 413
                    )

                download = selected_client.get(
                    selected_path + "&download=1&version=" + selected_course["version"],
                    base_url="https://coach.invalid",
                    headers=headers,
                )
                assert download.status_code == 200 and b"Selected by the learner" in download.data
                assert download.get_data(as_text=True) == (
                    "\n\n".join(chapter["pgn"] for chapter in selected_course["chapters"]) + "\n"
                )
                for old_course in (legacy, direct_course, old_recommendation):
                    old_download = selected_client.get(
                        selected_path + "&download=1&version=" + old_course["version"],
                        base_url="https://coach.invalid",
                        headers=headers,
                    )
                    assert old_download.status_code == 200
                    assert old_download.get_data(as_text=True) == (
                        "\n\n".join(chapter["pgn"] for chapter in old_course["chapters"]) + "\n"
                    )
                assert (
                    selected_client.get(
                        selected_path + "&download=1&version=" + "0" * 64,
                        base_url="https://coach.invalid",
                        headers=headers,
                    ).status_code
                    == 409
                )
                original_confirm = handoff_web.confirm
                late_records = []

                def late_confirm(db, identity, generation, course, deadline):
                    course["_revision_check"].args[3].expires = 0
                    return original_confirm(db, identity, generation, course, deadline)

                with checked_read.context() as late:
                    late.setattr(handoff_web, "confirm", late_confirm)
                    late.setattr(selected_web, "record", lambda *args: late_records.append(args))
                    for version in (
                        None,
                        old_recommendation["version"],
                        selected_course["version"],
                    ):
                        path = (
                            selected_path
                            if version is None
                            else (selected_path + "&download=1&version=" + version)
                        )
                        assert (
                            selected_client.get(
                                path, base_url="https://coach.invalid", headers=headers
                            ).status_code
                            == 503
                        )
                    assert late_records == []
                import chess_coach.opening_recommendation_handoff as handoff_owner

                with checked_read.context() as final_deadline:
                    final_deadline.setattr(
                        handoff_owner, "time", SimpleNamespace(monotonic=lambda: float("inf"))
                    )
                    final_deadline.setattr(
                        selected_web, "record", lambda *args: late_records.append(args)
                    )
                    assert (
                        selected_client.get(
                            selected_path, base_url="https://coach.invalid", headers=headers
                        ).status_code
                        == 503
                    )
                    assert late_records == []
                assert (
                    legacy_preview(
                        nomination_db, recent_root, "learner", game_id, decision_id, "b1c3"
                    )
                    == legacy
                )

                with admitted_study(
                    nomination_path,
                    recent_planning,
                    recent_root,
                    "learner",
                    game_id,
                    decision_id,
                    "b1c3",
                    legacy["version"],
                    browser=True,
                ) as (legacy_study, _budget, check):
                    assert legacy_study["course"]["preview_version"] == legacy["version"]
                    check()

                with admitted_study(
                    nomination_path,
                    recent_planning,
                    recent_root,
                    "learner",
                    game_id,
                    decision_id,
                    "b1c3",
                    old_recommendation["version"],
                    browser=True,
                ) as (old_study, _budget, check):
                    assert old_study["course"]["preview_version"] == old_recommendation["version"]
                    assert len(old_study["course"]["chapters"]) == 2
                    check()

                # Even an absent watched proof attempt becoming present must
                # invalidate the exact course before a Study action proceeds.
                absent = next(
                    path
                    for path in selected_course["_paths"]
                    if path.name.startswith("opening-public-proof-") and not path.exists()
                )
                # A newer, previously absent owned projection is not in the
                # legacy course path list but changes this revision rationale.
                from chess_coach.opening_public_proof_files import _path as proof_attempt_path
                from chess_coach.style_projection_contract import PREFIX as STYLE_PREFIX

                envelopes = [
                    json.loads(path.read_text())
                    for path in recent_planning.glob(f"{STYLE_PREFIX}-*.json")
                ]
                projection_binding = next(
                    value["binding"]
                    for value in envelopes
                    if value.get("payload") == prepared_style
                )
                absent_style = proof_attempt_path(
                    recent_planning, projection_binding, 2, prefix=STYLE_PREFIX
                )
                assert not absent_style.exists()
                with admitted_study(
                    nomination_path,
                    recent_planning,
                    recent_root,
                    "learner",
                    game_id,
                    decision_id,
                    "b1c3",
                    handoff_course["version"],
                    browser=True,
                ) as (handoff_study, _budget, check):
                    assert handoff_study["course"]["preview_version"] == handoff_course["version"]
                    check()
                    try:
                        absent.write_text("{}")
                        absent.chmod(0o400)
                        with pytest.raises(ValueError, match="source changed"):
                            check()
                    finally:
                        absent.unlink()

                    try:
                        absent_style.write_text("{}")
                        absent_style.chmod(0o400)
                        with pytest.raises(ValueError, match="projection changed"):
                            check()
                    finally:
                        absent_style.unlink()

                with admitted_study(
                    nomination_path,
                    recent_planning,
                    recent_root,
                    "learner",
                    game_id,
                    decision_id,
                    "b1c3",
                    selected_course["version"],
                    browser=True,
                ) as (study_course, _budget, check):
                    assert study_course["course"]["preview_version"] == selected_course["version"]
                    assert [item["kind"] for item in study_course["course"]["chapters"]] == [
                        "explanation",
                        "owned",
                        "public",
                    ]
                    before_paths = source_fingerprint(selected_course["_paths"])
                    try:
                        absent.write_text("{}")
                        absent.chmod(0o400)
                        assert source_fingerprint(selected_course["_paths"]) != before_paths
                        with pytest.raises(ValueError, match="source changed"):
                            check()
                    finally:
                        absent.unlink()

                    before_paths = source_fingerprint(selected_course["_paths"])
                    check()
                    try:
                        absent_style.write_text("{}")
                        absent_style.chmod(0o400)
                        assert source_fingerprint(selected_course["_paths"]) == before_paths
                        with pytest.raises(ValueError, match="projection changed"):
                            check()
                    finally:
                        absent_style.unlink()

                # The first preview's course index must remain pinned through watch setup.
                import os

                import chess_coach.opening_study_current as study_current

                broadcast_index = recent_planning / INDEX_NAME
                assert broadcast_index in selected_course["_paths"]
                original_watched = study_current.watched
                broadcast_stat = broadcast_index.stat()
                changed_before_watch = []

                def changed_watched(*args, **kwargs):
                    result = original_watched(*args, **kwargs)
                    os.utime(
                        broadcast_index,
                        ns=(broadcast_stat.st_atime_ns, broadcast_stat.st_mtime_ns + 1_000_000),
                    )
                    changed_before_watch.append(True)
                    return result

                try:
                    with checked_read.context() as race:
                        race.setattr(study_current, "watched", changed_watched)
                        with (
                            pytest.raises(ValueError, match="recommendation source changed"),
                            admitted_study(
                                nomination_path,
                                recent_planning,
                                recent_root,
                                "learner",
                                game_id,
                                decision_id,
                                "b1c3",
                                selected_course["version"],
                                browser=True,
                            ),
                        ):
                            pytest.fail("changed source was admitted")
                    assert changed_before_watch == [True]
                finally:
                    os.utime(
                        broadcast_index,
                        ns=(broadcast_stat.st_atime_ns, broadcast_stat.st_mtime_ns),
                    )

                # A replaced path must not be rebound to an already opened handle.
                import shutil

                isolated_db = tmp_path / "study-open-identity.sqlite"
                replacement_db = tmp_path / "study-replacement.sqlite"
                shutil.copyfile(nomination_path, isolated_db)
                shutil.copyfile(nomination_path, replacement_db)
                callbacks = []
                synthetic_first = {
                    **selected_course,
                    "_deadline": time.monotonic() + 25,
                    "_revision_check": lambda: callbacks.append(True),
                }

                def replace_after_open(*args, **kwargs):
                    result = original_watched(*args, **kwargs)
                    os.replace(replacement_db, isolated_db)
                    return result

                with checked_read.context() as replacement:
                    replacement.setattr(study_current, "current", lambda *_a, **_k: synthetic_first)
                    replacement.setattr(study_current, "watched", replace_after_open)
                    with (
                        pytest.raises(ValueError, match="opening source changed"),
                        admitted_study(
                            isolated_db,
                            recent_planning,
                            recent_root,
                            "learner",
                            game_id,
                            decision_id,
                            "b1c3",
                            selected_course["version"],
                            browser=True,
                        ),
                    ):
                        pytest.fail("replaced database path was admitted")
                assert not callbacks
            assert hashlib.sha256(nomination_path.read_bytes()).hexdigest() == nomination_hash
            import chess_coach.opening_fork_nomination_source as nomination_source

            original_lookup = nomination_source.lookup

            def missing_censor(*args, **kwargs):
                result = original_lookup(*args, **kwargs)
                if result is not None:
                    forks = result["branches"]["played"].get("forks", {})
                    forks.pop("censored", None)
                return result

            with patch.context() as incomplete:
                incomplete.setattr(nomination_source, "lookup", missing_censor)
                uncertain = exploration_report(nomination_db, recent_root, "learner", fork=True)
                assert uncertain["fork_nomination"]["status"] == "provisional"
                assert uncertain["fork_nomination"]["source"]["coverage_complete"] is False
                assert uncertain["fork_nomination"]["source"]["example"]["proof"]["branches"]

            def missing_reply(*args, **kwargs):
                result = original_lookup(*args, **kwargs)
                if result is not None:
                    forks = result["branches"]["played"].get("forks", {})
                    example = forks.get("example")
                    if example:
                        example["proof"]["branches"].pop()
                return result

            with patch.context() as incomplete:
                incomplete.setattr(nomination_source, "lookup", missing_reply)
                unavailable = exploration_report(nomination_db, recent_root, "learner", fork=True)
                assert unavailable["fork_nomination"]["reason"] == "current_public_fork_unavailable"
            prefix_path.chmod(0o600)
            try:
                with prefix_path.open("r+b") as stream:
                    stream.write(bytes([original_prefix[0] ^ 1]))
                stale = exploration_report(
                    nomination_db, recent_root, "learner", fork=True, revision=True
                )
                assert stale["branch_targets"] == {
                    "status": "withheld",
                    "reason": "source_or_deadline",
                }
                assert stale["fork_nomination"] == {
                    "status": "withheld",
                    "reason": "source_or_deadline",
                }
                assert (
                    stale["revision_judgments"]["reason"] == "current_fork_nomination_unavailable"
                )
                with pytest.raises(ValueError):
                    recommendation_preview(
                        nomination_db, recent_root, "learner", game_id, decision_id, "b1c3"
                    )
            finally:
                with prefix_path.open("r+b") as stream:
                    stream.write(original_prefix[:1])
                prefix_path.chmod(0o400)
            for evidence_id in evidence_ids:
                review_evidence(nomination_db, evidence_id, decision="accept", actor="fixture")
            accepted = exploration_report(nomination_db, recent_root, "learner", fork=True)
            assert accepted["fork_nomination"]["status"] == "provisional"
            assert accepted["fork_nomination"]["review"]["accepted"] == 2
            accepted_page = nomination_app.test_client().get(
                "/repertoire/explore?fork_nomination=1",
                base_url="https://coach.invalid",
                headers=headers,
            )
            assert b"The included observations have accepted reviews" in accepted_page.data
            assert b"Some observations are unreviewed" not in accepted_page.data
            assert b"Public coverage is limited or unknown" in accepted_page.data
            review_evidence(nomination_db, evidence_ids[0], decision="revoke", actor="fixture")
            withheld = exploration_report(nomination_db, recent_root, "learner", fork=True)
            assert withheld["fork_nomination"]["status"] == "withheld"

            # A source change after rendering must not publish the stale result.
            import os

            source_stat = prefix_path.stat()
            rendered = []

            def alter_after_render(_value):
                rendered.append(True)
                os.utime(
                    prefix_path, ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns + 1_000_000)
                )
                return "rendered"

            with pytest.raises(ValueError):
                exploration_report(
                    nomination_db,
                    recent_root,
                    "learner",
                    fork=True,
                    revision=True,
                    render=alter_after_render,
                )
            assert rendered == [True]
            nomination_db.close()

    finally:
        public.close()
        owned.close()


def _pawn_activity_index_workflow(tmp_path, monkeypatch):
    """Carry a conditional pawn-activity witness through the public profile."""
    import base64
    import contextlib
    import hashlib
    import random
    import subprocess

    import httpx

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_pawn_search as pawn_search
    import chess_coach.ops_opening_profile as profile_cli
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot

    moves = "d4 d5 c4 dxc4 e4 f5 exf5 Nf6 Nf3 Nh5 Ne5 Nf4 h3 Ng6 a3"
    board = chess.Board()
    for san in moves.split():
        board.push_san(san)
    played = chess.pgn.Game.from_board(board)
    played.headers.update(
        Event="Rated Blitz game",
        White="Reference 1",
        Black="Peer 1",
        Result="1-0",
        Date="2026.10.01",
        TimeControl="600+0",
        WhiteElo="1700",
        BlackElo="1650",
    )
    other = chess.pgn.Game()
    node = other.add_variation(chess.Move.from_uci("e2e4"))
    node.add_variation(chess.Move.from_uci("e7e5"))
    other.headers.update(
        Event="Rated Blitz game",
        White="Reference 2",
        Black="Peer 2",
        Result="1-0",
        Date="2026.10.01",
        TimeControl="600+0",
        WhiteElo="1700",
        BlackElo="1650",
    )
    root = tmp_path / "public-pawn-activity"
    planning, data = root / ".runtime" / "planning", root / ".runtime" / "data"
    planning.mkdir(parents=True, mode=0o700)
    data.mkdir(mode=0o700)
    db_path = data / "synthetic.sqlite"
    with monkeypatch.context() as patch:
        patch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        db = Database(db_path)
        db.initialize()
        import_snapshot(db)
        played.headers.update(
            White="learner",
            Black="synthetic peer",
            UTCDate="2026.01.02",
            UTCTime="12:06:00",
            TimeControl="600+0",
        )
        ingest_pgn(db, str(played))
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        position_id = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=1", (game_id,)
        ).fetchone()[0]
        classify_game(db, game_id, version=VERSION, source_url=SOURCE)
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        played.headers.update(White="Reference 1", Black="Peer 1")
        text = "\n\n".join([str(played), str(other)])
        noise = base64.b64encode(random.Random(799).randbytes(1_400_000)).decode()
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
                    "ETag": '"synthetic-pawn-activity"',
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
            "e2e4",
            "--reference",
            "recent",
            "--proof-kind",
            "pawn_activity",
        ]
        patch.setattr(sys, "argv", [*args, "--prepare-public"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            profile_cli.main()
        prepared = json.loads(output.getvalue())
        assert prepared["version"] == "public-opening-pawn-activity-v1"
        assert prepared["pawn_activity_policy"]["window"] == "initial"
        witness = prepared["branches"]["played"]["example"]
        assert witness is not None and witness["proof"]["move"] == "e5c4"
        assert witness["proof"]["gain"] == 1
        assert witness["proof"]["defense"]["pawn_origin"] == "d4"
        assert witness["proof"]["defense"]["target"] == "e5"
        assert prepared["branches"]["alternative"]["example"] is None

        def forbidden(*_args, **_kwargs):
            raise AssertionError("proof, engine, provider, or learning on private read")

        with patch.context() as read:
            read.setattr(pawn_search, "assess", forbidden)
            read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
            read.setattr(httpx.Client, "send", forbidden)
            read.setattr(mastery, "update_mastery", forbidden)
            read.setattr(objective_worker, "process", forbidden)
            read.setattr(sys, "argv", args)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            shown = json.loads(output.getvalue())["public_preparation"]
            assert shown["pawn_activity_status"] == "prepared"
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
            route = f"/repertoire/games/{game_id}/openings/{position_id}/profile"
            client = app.test_client()
            assert client.get(route, base_url="https://coach.invalid").status_code == 403
            query = {"reference": "recent", "alternative": "e2e4", "proof_kind": "pawn_activity"}
            page = client.get(
                route,
                query_string=query,
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert page.status_code == 200
            assert b"Prepared public pawn activity" in page.data
            assert b"Public example" in page.data
            assert b"Other replies and later threats are not assessed" in page.data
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
                assert b"No current pawn-activity preparation" in stale.data
            finally:
                with prefix_path.open("r+b") as stream:
                    stream.write(original[:1])
                prefix_path.chmod(0o400)
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before


def _pawn_endgame_index_workflow(tmp_path, monkeypatch):
    """Prepare and read later original-history pawn evidence from both branches."""
    import base64
    import contextlib
    import hashlib
    import random
    import subprocess
    import time

    import httpx

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_pawn_endgame_choice as endgame_choice
    import chess_coach.opening_public_pawn_endgame_game as endgame_game
    import chess_coach.opening_public_pawn_endgame_promotion as endgame_promotion
    import chess_coach.opening_public_pawn_endgame_proof as endgame_proof
    import chess_coach.ops_opening_profile as profile_cli
    import chess_coach.pawn_tables as pawn_tables
    from chess_coach.opening_classification import classify_game
    from chess_coach.opening_full_history_build import build as build_history
    from chess_coach.opening_profile_cli_db import private_database
    from chess_coach.opening_public_fork_later import bound
    from chess_coach.opening_public_pawn_endgame import evaluate
    from chess_coach.opening_public_pawn_endgame_policy import policy
    from chess_coach.opening_public_proof_source import binding
    from chess_coach.opening_recent_acquire import acquire
    from chess_coach.opening_recent_index import build as build_recent
    from chess_coach.opening_recent_source import PREFIX_BYTES, PREFIX_NAME
    from chess_coach.opening_snapshot import SOURCE, VERSION, import_snapshot

    played_moves = [
        "g1f3",
        "d7d5",
        "d2d4",
        "g8f6",
        "h2h4",
        "c7c5",
        "d4c5",
        "g7g5",
        "d1d5",
        "g5h4",
        "d5f7",
        "e8f7",
        "h1h4",
        "b7b5",
        "c5b6",
        "d8b6",
        "h4h7",
        "h8h7",
        "a2a4",
        "b6f2",
        "e1f2",
        "e7e6",
        "e2e4",
        "f6e4",
        "f2e3",
        "e4d2",
        "f3d2",
        "a7a5",
        "g2g4",
        "h7h2",
        "b2b4",
        "a5b4",
        "c2c3",
        "a8a4",
        "c3b4",
        "h2d2",
        "c1d2",
        "a4a1",
        "d2c3",
        "f8b4",
        "c3b4",
        "a1b1",
        "g4g5",
        "b1b4",
        "g5g6",
        "f7g6",
        "f1h3",
        "e6e5",
        "h3c8",
        "b4c4",
        "c8h3",
        "e5e4",
        "h3e6",
        "c4c2",
        "e6g4",
        "c2c3",
        "e3d2",
        "c3g3",
        "g4d7",
        "b8d7",
        "d2c1",
        "d7b6",
        "c1b1",
        "e4e3",
        "b1c2",
        "e3e2",
        "c2b1",
        "g3c3",
        "b1a1",
        "c3g3",
        "a1a2",
        "g3c3",
        "a2b2",
        "c3c4",
        "b2b1",
        "c4d4",
        "b1a2",
        "d4b4",
        "a2a1",
        "b4d4",
        "a1b2",
        "g6f7",
        "b2c1",
        "f7e8",
        "c1b2",
        "b6c8",
        "b2a2",
        "d4d6",
        "a2b1",
        "e8d8",
        "b1a1",
        "d6c6",
        "a1a2",
        "c6c4",
        "a2b3",
        "c8d6",
        "b3a2",
        "d6e8",
        "a2b3",
        "c4c5",
        "b3a4",
        "d8c8",
        "a4b4",
        "e8g7",
        "b4c5",
        "g7e6",
        "c5d5",
        "c8b8",
        "d5e6",
        "e2e1q",
    ]
    alternative_moves = ["g1f3", "g8f6", "d2d4", "d7d5", *played_moves[4:]]
    initial_boards = []
    for history in (played_moves, alternative_moves):
        board = chess.Board()
        for uci in history[:4]:
            board.push_uci(uci)
        initial_boards.append(board)
    assert initial_boards[0].board_fen() == initial_boards[1].board_fen()
    assert initial_boards[0].halfmove_clock != initial_boards[1].halfmove_clock
    for board in initial_boards:
        board.push_uci("h2h4")
    assert initial_boards[0].fen() == initial_boards[1].fen()

    boards = []
    for history in (played_moves, alternative_moves):
        board = chess.Board()
        for uci in history[:-1]:
            board.push_uci(uci)
        assert board.turn == chess.BLACK and board.halfmove_clock == 0
        assert board.occupied == board.kings | board.pawns
        assert board.parse_uci("e2e1q") in board.legal_moves
        assert board.parse_uci("e2e1n") in board.legal_moves
        boards.append(board.copy(stack=True))
        board.push_uci(history[-1])
    assert boards[0].fen() == boards[1].fen()
    assert tuple(boards[0].move_stack) != tuple(boards[1].move_stack)

    def public_game(history, number):
        board = chess.Board()
        for uci in history:
            board.push_uci(uci)
        game = chess.pgn.Game.from_board(board)
        game.headers.update(
            Event="Rated Blitz game",
            White=f"Reference {number}",
            Black=f"Peer {number}",
            Result="0-1",
            Date="2026.10.01",
            TimeControl="600+0",
            WhiteElo="1700",
            BlackElo="1650",
        )
        return game

    played = public_game(played_moves, 1)
    alternative = public_game(alternative_moves, 2)
    root = tmp_path / "public-pawn-endgame"
    planning, data = root / ".runtime" / "planning", root / ".runtime" / "data"
    planning.mkdir(parents=True, mode=0o700)
    data.mkdir(mode=0o700)
    db_path = data / "synthetic.sqlite"
    with monkeypatch.context() as patch:
        patch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        db = Database(db_path)
        db.initialize()
        import_snapshot(db)
        played.headers.update(
            White="synthetic peer", Black="learner", UTCDate="2026.01.02", UTCTime="12:06:00"
        )
        ingest_pgn(db, str(played))
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        position_id = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=2", (game_id,)
        ).fetchone()[0]
        classify_game(db, game_id, version=VERSION, source_url=SOURCE)
        db.close()
        before = hashlib.sha256(db_path.read_bytes()).hexdigest()
        played.headers.update(White="Reference 1", Black="Peer 1")
        text = "\n\n".join((str(played), str(alternative)))
        noise = base64.b64encode(random.Random(802).randbytes(1_400_000)).decode()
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
                    "ETag": '"synthetic-pawn-endgame"',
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
            "pawn_endgame",
            "--fork-window",
            "terminal",
        ]
        patch.setattr(sys, "argv", args)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            profile_cli.main()
        assert json.loads(output.getvalue())["public_preparation"] is None

        # One source-bound low-node scan must report unknown, not a negative result.
        start = time.monotonic()
        with private_database(root, "learner") as read_db:
            base, _ = binding(read_db, root, "learner", game_id, position_id, "g8f6", start + 30)
        full = bound(root, "learner", start + 30)
        selected = policy(base, full[1], "terminal")
        with patch.context() as limited:
            limited.setattr(endgame_game, "MAX_NODES", 1)
            result, _, _ = evaluate(full[0], selected, start, start + 20)
        assert result["played"]["example"] is None
        assert result["played"]["preparation_incomplete"] >= 1

        # Interrupt a real alternative scan after its push: the source board is restored.
        from types import SimpleNamespace

        import chess_coach.opening_public_mate as collector

        entered = {"value": False}
        original_alternative = endgame_choice._alternative
        original_check = endgame_game._check

        def interrupted_alternative(board, *arguments):
            before_fen, before_stack = board.fen(), tuple(board.move_stack)
            entered["value"] = True
            try:
                return original_alternative(board, *arguments)
            finally:
                assert board.fen() == before_fen
                assert tuple(board.move_stack) == before_stack

        def interrupted_check(deadline):
            if entered["value"]:
                raise TimeoutError("fixture deadline")
            original_check(deadline)

        with patch.context() as interrupted:
            interrupted.setattr(endgame_choice, "_alternative", interrupted_alternative)
            interrupted.setattr(endgame_game, "_check", interrupted_check)
            interrupted.setattr(collector, "time", SimpleNamespace(monotonic=lambda: start + 21))
            timed, _, _ = evaluate(full[0], selected, start, start + 20)
        assert entered["value"]
        assert timed["played"]["interrupted"] is True
        assert timed["played"]["example"] is None

        # A later timeout retains the first independently rechecked choice only.
        calls = {"count": 0}

        def interrupted_after_choice(board, *arguments):
            calls["count"] += 1
            if calls["count"] == 3:
                raise TimeoutError("fixture deadline after one verified choice")
            return original_alternative(board, *arguments)

        with patch.context() as partial:
            partial.setattr(endgame_choice, "_alternative", interrupted_after_choice)
            partial_result, _, _ = evaluate(full[0], selected, start, start + 20)
        partial_played = partial_result["played"]
        assert partial_played["interrupted"] is True
        assert partial_played["preparation_incomplete"] >= 1
        partial_proof = partial_played["example"]["proof"]
        assert partial_proof["interrupted"] is True
        partial_choices = {item["move"]["uci"]: item for item in partial_proof["alternatives"]}
        assert partial_choices["e2e1b"]["status"] == "complete"
        assert partial_choices["e2e1n"]["status"] == "unknown"
        assert partial_choices["e2e1n"]["reason"] == "deadline"

        patch.setattr(sys, "argv", [*args, "--prepare-public"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            profile_cli.main()
        prepared = json.loads(output.getvalue())
        assert prepared["pawn_endgame_policy"]["window"] == "terminal"
        assert prepared["pawn_endgame_policy"]["promotion"] == {
            "version": "public-promotion-v1",
            "verifier": "promotion-verifier-v1",
            "objectives": {"promote_now": 1, "force_promotion_within_two": 3},
            "reply_limit": 100,
            "nodes_per_game_shared": 6000,
        }
        for label in ("played", "alternative"):
            branch = prepared["branches"][label]
            assert branch["eligible"] == branch["selected"] == branch["supported"] == 1
            assert branch["censored"] == 1 and branch["skipped_later_plies"] == 37
            example = branch["example"]
            assert example["ply"] == 110 and example["recorded_uci"] == "e2e1q"
            assert example["proof"]["lower"] == example["proof"]["upper"] == 1
            choices = {item["move"]["uci"]: item for item in example["proof"]["alternatives"]}
            assert choices["e2e1q"]["result"] == "preserves"
            assert choices["e2e1n"]["result"] == "worsens"
            assert choices["e2e1q"]["promotion"] == choices["e2e1n"]["promotion"] == "supported"
            assert example["nodes_used"] <= 6000
            from chess_coach.opening_integrated_example import example as compact_example

            compact = compact_example(example)
            compact_choices = {
                item["move"]["uci"]: item for item in compact["proof"]["alternatives"]
            }
            assert compact["side_to_move"] == example["side_to_move"]
            assert compact_choices["e2e1q"]["result"] == "preserves"
            assert compact_choices["e2e1n"]["result"] == "worsens"
            assert compact_choices["e2e1n"]["status"] == choices["e2e1n"]["status"]
            assert "promotion_proof" not in compact_choices["e2e1n"]

        def forbidden(*_args, **_kwargs):
            raise AssertionError("proof, engine, provider, or learning on private read")

        with patch.context() as read:
            read.setattr(endgame_proof, "bounds", forbidden)
            read.setattr(endgame_choice, "_alternative", forbidden)
            read.setattr(endgame_promotion, "judge", forbidden)
            read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
            read.setattr(httpx.Client, "send", forbidden)
            read.setattr(mastery, "update_mastery", forbidden)
            read.setattr(objective_worker, "process", forbidden)
            read.setattr(sys, "argv", args)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                profile_cli.main()
            shown = json.loads(output.getvalue())["public_preparation"]
            assert shown["pawn_endgame_status"] == "prepared"
            assert shown["branches"] == prepared["branches"]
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
            query = {
                "reference": "recent",
                "alternative": "g8f6",
                "proof_kind": "pawn_endgame",
                "fork_window": "terminal",
            }
            page = client.get(
                route,
                query_string=query,
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert page.status_code == 200 and b"Prepared public later pawn endgames" in page.data
            assert page.data.count(b"Public example") == 2
            with read.context() as missing:
                missing.setattr(pawn_tables, "verified_manifest", lambda *_: None)
                unavailable = client.get(
                    route,
                    query_string=query,
                    base_url="https://coach.invalid",
                    headers={"Tailscale-User-Login": "fixture"},
                )
                assert b"No current pawn-endgame preparation" in unavailable.data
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
                assert b"No current pawn-endgame preparation" in stale.data
            finally:
                with prefix_path.open("r+b") as stream:
                    stream.write(original[:1])
                prefix_path.chmod(0o400)
        assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before


def _prepared_style_projection_workflow(source_path, tmp_path, monkeypatch, capsys):
    """Prepare and privately read the actual owned-style projection."""
    import hashlib
    import sqlite3

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.material_witness as material_witness
    import chess_coach.objective_worker as objective_worker
    import chess_coach.ops_style_projection as projection_cli
    import chess_coach.style_projection as projection
    import chess_coach.style_projection_budget as projection_budget
    import chess_coach.style_projection_capture as projection_capture
    import chess_coach.style_projection_read as projection_read
    import chess_coach.style_protection_proof as protection
    import chess_coach.style_report as report_module
    import chess_coach.web_style as web_style
    from chess_coach.deep_selection_source import learner_key
    from chess_coach.opening_profile_cli_db import private_database

    root = tmp_path / "prepared-owned-style"
    planning = root / ".runtime" / "planning"
    data = root / ".runtime" / "data"
    planning.mkdir(parents=True, mode=0o700)
    data.mkdir(mode=0o700)
    path = data / "synthetic.sqlite"
    with sqlite3.connect(source_path) as original, sqlite3.connect(path) as copied:
        original.backup(copied)
    monkeypatch.setenv("CHESS_DB", str(path))
    monkeypatch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
    from chess_coach.opening_classification import classify_game
    from chess_coach.openings import import_rows

    fixture_db = Database(path)
    import_rows(
        fixture_db,
        [{"eco": "C20", "name": "Invented opening", "moves": "e4 e5 Nf3"}],
        version="fixture-v1",
        source_url="https://example.invalid/opening",
    )
    classify_game(fixture_db, 1, version="fixture-v1", source_url="https://example.invalid/opening")
    fixture_db.close()

    # A second invented game begins stale; swapping which single candidate is current
    # keeps candidate and uncertainty counts unchanged but changes membership.
    with sqlite3.connect(path) as writer:
        writer.execute(
            """INSERT INTO games(source,source_id,pgn,event,site,date,round,white,black,result,
            time_control,white_elo,black_elo,variant,termination)
            SELECT 'fixture-copy','second',pgn,event,site,date,round,white,black,result,
            time_control,white_elo,black_elo,variant,termination FROM games WHERE id=1"""
        )
        second = writer.execute("SELECT max(id) FROM games").fetchone()[0]
    with private_database(root, LEARNER) as db:
        expected = style_report(db, LEARNER, max_games=10)
    assert len(expected["dimensions"]) == 19
    position = expected["observations"][0]["position_id"]

    args = ["style-projection", "--project-root", str(root), "--learner", LEARNER]
    monkeypatch.setattr(sys, "argv", [*args, "--prepare"])
    projection_cli.main()
    prepared = json.loads(capsys.readouterr().out)
    assert prepared["profile"]["dimensions"] == expected["dimensions"]
    assert prepared["profile"]["coverage"] == expected["coverage"]
    assert prepared["profile"]["dimensions"]["protect_guard"]["direction"] is None
    assert prepared["profile"]["dimensions"]["protect_guard"]["trend"] is None
    assert prepared["scope"].startswith("source-current bounded observation")

    # An independently copied database can change after the projection is captured.
    # The original fixture and its hash are not restored or rewritten by this control.
    import time

    from chess_coach.opening_integrated_database import database as bound_database
    from chess_coach.opening_integrated_projection import projection as integrated_projection

    race_root = tmp_path / "projection-race"
    race_data = race_root / ".runtime" / "data"
    race_planning = race_root / ".runtime" / "planning"
    race_data.mkdir(parents=True, mode=0o700)
    race_planning.mkdir(mode=0o700)
    race_path = race_data / "isolated.sqlite"
    with sqlite3.connect(path) as original, sqlite3.connect(race_path) as copied:
        original.backup(copied)
    with monkeypatch.context() as isolated:
        isolated.setenv("CHESS_DB", str(race_path))
        projection.prepare(race_root, LEARNER)
        with (
            bound_database(race_root, LEARNER) as (_public_db, opened),
            integrated_projection(
                race_root, LEARNER, race_path, time.monotonic() + 12, opened
            ) as captured,
        ):
            assert captured.value is not None
            with sqlite3.connect(race_path) as writer:
                writer.execute("UPDATE games SET result='1-0' WHERE id=1")
            with pytest.raises(ValueError, match="projection"):
                captured.confirm()

    def forbidden(*_args, **_kwargs):
        raise AssertionError("report, proof, engine, provider or learning on prepared read")

    with monkeypatch.context() as read:
        read.setattr(report_module, "style_report", forbidden)
        read.setattr(web_style, "style_report", forbidden)
        read.setattr(objective_worker, "process", forbidden)
        read.setattr(material_witness, "verified_witness", forbidden)
        read.setattr(protection, "proof", forbidden)
        read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
        read.setattr(httpx.Client, "send", forbidden)
        read.setattr(mastery, "update_mastery", forbidden)
        read.setattr(sys, "argv", args)
        projection_cli.main()
        shown = json.loads(capsys.readouterr().out)
        assert shown == prepared
        assert projection.read(root, "different-subject") is None
        before_get = hashlib.sha256(path.read_bytes()).hexdigest()
        app = create_app(
            db_path=path,
            project_root=root,
            subject=LEARNER,
            actor="fixture",
            corpus="test",
            login="login",
            origin="https://coach.invalid",
        )
        client = app.test_client()
        assert (
            client.get("/style-choices/prepared", base_url="https://coach.invalid").status_code
            == 403
        )
        page = client.get(
            "/style-choices/prepared",
            base_url="https://coach.invalid",
            headers={"Tailscale-User-Login": "login"},
        )
        assert page.status_code == 200 and b"Prepared choice profile" in page.data
        assert b"Source decisions" in page.data
        assert len(page.data) <= 131072
        assert hashlib.sha256(path.read_bytes()).hexdigest() == before_get

        with read.context() as changed_version:
            changed_version.setattr(projection_read, "VERSION", "future-projection-contract")
            assert projection.read(root, LEARNER) is None

        # A source change after slot lookup is caught before the response is returned.
        old_latest = projection_read.latest

        def changing_latest(*arguments, **options):
            value = old_latest(*arguments, **options)
            with sqlite3.connect(path) as writer:
                writer.execute("UPDATE games SET result='1-0' WHERE id=1")
            return value

        with read.context() as racing:
            racing.setattr(projection_read, "latest", changing_latest)
            assert projection.read(root, LEARNER) is None
        with sqlite3.connect(path) as writer:
            writer.execute("UPDATE games SET result='*' WHERE id=1")
        assert projection.read(root, LEARNER) == prepared

        # Same candidate/unknown counts but different selected game IDs.
        with sqlite3.connect(path) as writer:
            original = writer.execute(
                "SELECT version,status,started_at,white_identity,black_identity "
                "FROM style_game_times WHERE game_id=1"
            ).fetchone()
            stale = writer.execute(
                "SELECT version,status,started_at,white_identity,black_identity "
                "FROM style_game_times WHERE game_id=?",
                (second,),
            ).fetchone()
            writer.execute(
                "UPDATE style_game_times SET version=?,status=?,started_at=?,white_identity=?,"
                "black_identity=? WHERE game_id=1",
                stale,
            )
            writer.execute(
                "UPDATE style_game_times SET version=?,status=?,started_at=?,white_identity=?,"
                "black_identity=? WHERE game_id=?",
                (*original, second),
            )
        assert projection.read(root, LEARNER) is None
        with sqlite3.connect(path) as writer:
            writer.execute(
                "UPDATE style_game_times SET version=?,status=?,started_at=?,white_identity=?,"
                "black_identity=? WHERE game_id=1",
                original,
            )
            writer.execute(
                "UPDATE style_game_times SET version=?,status=?,started_at=?,white_identity=?,"
                "black_identity=? WHERE game_id=?",
                (*stale, second),
            )
        assert projection.read(root, LEARNER) == prepared

        # A result and a position clock are each inputs even with identical game IDs.
        for statement, inverse in (
            (
                "UPDATE games SET result='1/2-1/2' WHERE id=1",
                "UPDATE games SET result=? WHERE id=1",
            ),
            (
                "UPDATE positions SET clock_seconds=17 WHERE id=?",
                "UPDATE positions SET clock_seconds=? WHERE id=?",
            ),
        ):
            with sqlite3.connect(path) as writer:
                if "games" in statement:
                    old = writer.execute("SELECT result FROM games WHERE id=1").fetchone()[0]
                    writer.execute(statement)
                    restore = (old,)
                else:
                    old = writer.execute(
                        "SELECT clock_seconds FROM positions WHERE id=?", (position,)
                    ).fetchone()[0]
                    writer.execute(statement, (position,))
                    restore = (old, position)
            assert projection.read(root, LEARNER) is None
            with sqlite3.connect(path) as writer:
                writer.execute(inverse, restore)
            assert projection.read(root, LEARNER) == prepared

        # The original game text is bound even when the selected game ID is unchanged.
        with sqlite3.connect(path) as writer:
            original_pgn = writer.execute("SELECT pgn FROM games WHERE id=1").fetchone()[0]
            original_time = writer.execute(
                "SELECT version,status,started_at,white_identity,black_identity "
                "FROM style_game_times WHERE game_id=1"
            ).fetchone()
            writer.execute("UPDATE games SET pgn=? WHERE id=1", (original_pgn + " ",))
        assert projection.read(root, LEARNER) is None
        with sqlite3.connect(path) as writer:
            writer.execute("UPDATE games SET pgn=? WHERE id=1", (original_pgn,))
            writer.execute(
                "UPDATE style_game_times SET version=?,status=?,started_at=?,white_identity=?,"
                "black_identity=? WHERE game_id=1",
                original_time,
            )
        assert projection.read(root, LEARNER) == prepared

        with sqlite3.connect(path) as writer:
            node, old_name = writer.execute(
                "SELECT id,name FROM opening_nodes ORDER BY id LIMIT 1"
            ).fetchone()
            writer.execute(
                "UPDATE opening_nodes SET name=? WHERE id=?", (old_name + " changed", node)
            )
        assert projection.read(root, LEARNER) is None
        with sqlite3.connect(path) as writer:
            writer.execute("UPDATE opening_nodes SET name=? WHERE id=?", (old_name, node))
        assert projection.read(root, LEARNER) == prepared

        # Current deep configuration, latest attempt and selected-pointer absence matter.
        mutations = (
            ("deep_analysis_jobs", "config_json"),
            ("deep_analysis_attempts", "detail"),
        )
        for table, column in mutations:
            with sqlite3.connect(path) as writer:
                row_id, old = writer.execute(
                    f"SELECT id,{column} FROM {table} ORDER BY id DESC LIMIT 1"
                ).fetchone()
                writer.execute(f"UPDATE {table} SET {column}=? WHERE id=?", (old + " ", row_id))
            assert projection.read(root, LEARNER) is None
            with sqlite3.connect(path) as writer:
                writer.execute(f"UPDATE {table} SET {column}=? WHERE id=?", (old, row_id))
            assert projection.read(root, LEARNER) == prepared

        with sqlite3.connect(path) as writer:
            current = writer.execute(
                "SELECT game_id,learner_key,selection_id FROM deep_selection_current "
                "WHERE game_id=1"
            ).fetchone()
            writer.execute("DELETE FROM deep_selection_current WHERE game_id=1")
        assert projection.read(root, LEARNER) is None
        with sqlite3.connect(path) as writer:
            writer.execute(
                "INSERT INTO deep_selection_current(game_id,learner_key,selection_id) "
                "VALUES(?,?,?)",
                current,
            )
        assert projection.read(root, LEARNER) == prepared

        # The SQLite length ceiling rejects the oversized record before Python can use it.
        with sqlite3.connect(path) as writer:
            job, old_config = writer.execute(
                "SELECT id,config_json FROM deep_analysis_jobs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            writer.execute(
                "UPDATE deep_analysis_jobs SET config_json=? WHERE id=?",
                ('{"padding":"' + "x" * 1048576 + '"}', job),
            )
        assert projection.read(root, LEARNER) is None
        with sqlite3.connect(path) as writer:
            writer.execute(
                "UPDATE deep_analysis_jobs SET config_json=? WHERE id=?", (old_config, job)
            )
        assert projection.read(root, LEARNER) == prepared

        with read.context() as tiny:
            tiny.setattr(projection_budget, "MAX_ROWS", 1)
            assert projection.read(root, LEARNER) is None
        with read.context() as tiny_bytes:
            tiny_bytes.setattr(projection_budget, "TOTAL_BYTES", 64)
            assert projection.read(root, LEARNER) is None
        with read.context() as expired:
            from types import SimpleNamespace

            expired.setattr(projection_budget, "time", SimpleNamespace(monotonic=lambda: 10**12))
            assert projection.read(root, LEARNER) is None

    # An oversized encoded result must not publish a partial immutable slot.
    original_project = projection_capture.project

    def oversized(report):
        result = original_project(report)
        result["sample_note"] += "x" * 131072
        return result

    slots = set(planning.glob("style-choice-projection-*.json"))
    with monkeypatch.context() as too_large:
        too_large.setattr(projection_capture, "project", oversized)
        with pytest.raises(ValueError):
            projection.prepare(root, LEARNER)
    assert set(planning.glob("style-choice-projection-*.json")) == slots

    # A newly available material source and a later review invalidate separate bindings.
    from chess_coach.learner_identity import normalize_identity
    from chess_coach.material_policy import MAPPER

    with sqlite3.connect(path) as writer:
        row = writer.execute(
            """INSERT INTO mapping_runs(producer,position_id,subject,operation,scope_key,
            mapper_version,input_json,input_hash,output_hash,created_at,status)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                MAPPER,
                position,
                normalize_identity(LEARNER),
                "prevent",
                "material-v1",
                "1.0.0",
                "{}",
                "a" * 64,
                "b" * 64,
                "2026-01-01T00:00:00Z",
                "active",
            ),
        )
        mapping = row.lastrowid
        row = writer.execute(
            """INSERT INTO evidence_mappings(position_id,skill,operation,outcome,confidence,
            subject,mapping_run_id) VALUES(?,?,?,?,?,?,?)""",
            (
                position,
                "hanging_piece",
                "prevent",
                "success",
                0.8,
                normalize_identity(LEARNER),
                mapping,
            ),
        )
        evidence = row.lastrowid
    assert projection.read(root, LEARNER) is None
    with_source = projection.prepare(root, LEARNER)
    assert projection.read(root, LEARNER) == with_source
    with sqlite3.connect(path) as writer:
        writer.execute(
            """INSERT INTO evidence_review_events(evidence_id,decision,actor,rationale,reviewed_at)
            VALUES(?,?,?,?,?)""",
            (evidence, "accept", "fixture", None, "2026-01-02T00:00:00Z"),
        )
    assert projection.read(root, LEARNER) is None
    reviewed = projection.prepare(root, LEARNER)
    assert projection.read(root, LEARNER) == reviewed

    # A pending slot older than the newest 100 cycles is still in the exact aggregate.
    with sqlite3.connect(path) as writer:
        first_sequence = writer.execute(
            "SELECT COALESCE(MAX(sequence),-1)+1 FROM style_schedule_cycles WHERE learner_key=?",
            (learner_key(LEARNER),),
        ).fetchone()[0]
        cycle_ids = []
        for sequence in range(first_sequence, first_sequence + 102):
            row = writer.execute(
                "INSERT INTO style_schedule_cycles(learner_key,sequence,coverage_json) VALUES(?,?,?)",
                (learner_key(LEARNER), sequence, "{}"),
            )
            cycle_ids.append(row.lastrowid)
        row = writer.execute(
            """INSERT INTO style_schedule_slots(cycle_id,kind,game_id,position_id,status,detail)
            VALUES(?,?,?,?,?,?)""",
            (cycle_ids[0], "target", 1, position, "ready", "fixture"),
        )
        old_slot = row.lastrowid
    assert projection.read(root, LEARNER) is None
    scheduled = projection.prepare(root, LEARNER)
    assert projection.read(root, LEARNER) == scheduled
    with sqlite3.connect(path) as writer:
        writer.execute("UPDATE style_schedule_slots SET status='complete' WHERE id=?", (old_slot,))
    assert projection.read(root, LEARNER) is None
    refreshed = projection.prepare(root, LEARNER)
    assert projection.read(root, LEARNER) == refreshed

    # A previously absent current-slot request and its attempt are distinct edges.
    fake_engine = root / "fixture-engine"
    fake_engine.write_text("invented executable input\n")
    fake_engine.chmod(0o700)
    with sqlite3.connect(path) as writer:
        row = writer.execute(
            """INSERT INTO style_schedule_slots(cycle_id,kind,game_id,position_id,status,detail)
            VALUES(?,?,?,?,?,?)""",
            (cycle_ids[-1], "control", 1, position, "ready", "fixture"),
        )
        slot = row.lastrowid
    assert projection.read(root, LEARNER) is None
    with_slot = projection.prepare(root, LEARNER)
    assert projection.read(root, LEARNER) == with_slot
    with sqlite3.connect(path) as writer:
        row = writer.execute(
            """INSERT INTO purpose_analysis_requests(game_id,position_id,learner_key,purpose,
            policy_version,source_fingerprint,config_json,request_fingerprint,status)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                1,
                position,
                learner_key(LEARNER),
                "candidate-comparison",
                "candidate-comparison-v1",
                "c" * 64,
                json.dumps({"engine_path": str(fake_engine)}),
                "d" * 64,
                "pending",
            ),
        )
        request_id = row.lastrowid
        writer.execute(
            "UPDATE style_schedule_slots SET request_id=? WHERE id=?", (request_id, slot)
        )
    assert projection.read(root, LEARNER) is None
    with_request = projection.prepare(root, LEARNER)
    assert projection.read(root, LEARNER) == with_request
    fake_engine.write_text("changed invented input\n")
    assert projection.read(root, LEARNER) is None
    engine_refreshed = projection.prepare(root, LEARNER)
    assert projection.read(root, LEARNER) == engine_refreshed
    with sqlite3.connect(path) as writer:
        writer.execute(
            """INSERT INTO purpose_analysis_attempts(request_id,attempt_number,status,detail,result_json)
            VALUES(?,?,?,?,?)""",
            (request_id, 1, "interrupted", "fixture", "{}"),
        )
    assert projection.read(root, LEARNER) is None

    # Schema changes are not silently accepted under the earlier binding.
    after_attempt = projection.prepare(root, LEARNER)
    assert projection.read(root, LEARNER) == after_attempt
    with sqlite3.connect(path) as writer:
        writer.execute("CREATE TABLE fixture_schema_change(id INTEGER PRIMARY KEY)")
    assert projection.read(root, LEARNER) is None


def _skewer_prevention_workflow(
    root, db_path, args, planning, prefix_path, monkeypatch, full, base, known_moves
):
    """Exercise the qualified setup kernel and real public unavailable branches."""
    import contextlib
    import hashlib
    import io
    import time

    import httpx
    import pytest

    import chess_coach.mastery as mastery
    import chess_coach.objective_worker as objective_worker
    import chess_coach.opening_public_proof_evaluate as proof_evaluate
    import chess_coach.opening_public_skewer_prevention_kernel as kernel
    import chess_coach.opening_public_skewer_prevention_scan as scan_module
    import chess_coach.ops_opening_profile as profile_cli
    from chess_coach.opening_public_skewer_prevention_budget import Budget, Incomplete
    from chess_coach.skewer_prevention_types import Request

    setup = "4q3/7p/8/4k3/8/1b6/p6K/R7 w - - 7 1"
    board = chess.Board(setup)
    board.push_uci("a1a2")
    request = Request(
        setup,
        ("a1a2",),
        board.fen(),
        "a2",
        "R",
        "e5",
        "e8",
        "q",
        "h7h6",
        "a2e2",
        "b3a2",
    )
    original_position = board.fen(), tuple(board.move_stack)
    budget = Budget(time.monotonic() + 10)
    certificate = kernel.qualify(request, budget)
    assert (board.fen(), tuple(board.move_stack)) == original_position
    assert certificate is not None and budget.calls == 2
    assert certificate["request"]["setup_fen"] == setup
    assert certificate["boundary"].startswith("Conditional on the declared setup")
    assert certificate["replies"]

    # This isolated fault injection carries the real setup certificate, not a public example.
    def partial(*_args):
        yield {"certificate": certificate}
        raise Incomplete("later synthetic cutoff")

    with monkeypatch.context() as interrupted:
        interrupted.setattr(scan_module, "_position", partial)
        result = scan_module.scan([(1, board, None)], {}, {}, (), (), time.monotonic() + 10)
    assert result["example"]["certificate"] == certificate and result["incomplete"]
    assert result["unfinished"] == 1

    # A real selected original-history record expires before any candidate is touched.
    import sqlite3

    from chess_coach.opening_public_proof_coverage import _selected
    from chess_coach.opening_public_skewer_prevention_game import inspect as inspect_prevention
    from chess_coach.opening_public_skewer_prevention_policy import policy as prevention_policy

    current = prevention_policy(base, full[1], "initial")
    current = {**current, "index_sha256": full[1]}
    until = time.monotonic() + 20
    with sqlite3.connect(full[0][0].as_uri() + "?mode=ro&immutable=1", uri=True) as indexed:
        rows, _ = _selected(indexed, current, base["source"]["played"], until)
        row = next(
            row
            for row in rows
            if json.loads(
                indexed.execute(
                    "SELECT moves FROM histories WHERE game_id=?", (row[0],)
                ).fetchone()[0]
            )
            == known_moves
        )
        with monkeypatch.context() as untouched:

            def expire_before_first(_budget):
                raise Incomplete("synthetic untouched deadline")

            untouched.setattr(Budget, "check", expire_before_first)
            item = inspect_prevention(indexed, row, current, base["source"]["played"], until)
    assert item["analyzed"] == item["unsupported"] == item["checked"] == 0
    assert item["calls"] == item["probes"] == 0
    assert item["unvisited"] > 0 and item["preparation_incomplete"] == 1

    # The public request builder refuses this declared setup: it is not a standard-start game.
    import chess_coach.opening_public_skewer_prevention_example as example_module

    with pytest.raises(ValueError, match="standard-start history"):
        example_module.request(
            board,
            chess.Move.from_uci("b3a2"),
            board.piece_at(chess.A2),
            chess.Move.from_uci("h7h6"),
            chess.Move.from_uci("a2e2"),
            chess.E8,
            board.piece_at(chess.E8),
        )
    # Refuse an oversized complete certificate; never truncate its reply tree.
    with monkeypatch.context() as small:
        small.setattr(example_module, "MAX_BYTES", 3)
        assert (
            example_module.example(
                {"source": "fixture", "record": 1},
                {},
                (),
                (),
                1,
                board,
                chess.Move.from_uci("b3a2"),
                certificate,
            )
            is None
        )
    limited = Budget(time.monotonic() + 10)
    limited.calls = 15
    with pytest.raises(Incomplete):
        kernel.qualify(request, limited)
    assert limited.calls == 16
    with pytest.raises(Incomplete):
        kernel.qualify(request, Budget(time.monotonic() - 1))

    extra = ["--proof-kind", "skewer_prevention", "--fork-window", "continuation"]
    monkeypatch.setattr(sys, "argv", [*args, *extra])
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        profile_cli.main()
    assert json.loads(output.getvalue())["public_preparation"] is None
    monkeypatch.setattr(sys, "argv", [*args, "--prepare-public", *extra])
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        profile_cli.main()
    prepared = json.loads(output.getvalue())
    assert prepared["version"] == "public-opening-skewer-prevention-v1"
    assert prepared["skewer_prevention_policy"]["window"] == "continuation"
    assert prepared["skewer_prevention_policy"]["calls_per_game"] == 16
    assert prepared["skewer_prevention_policy"]["geometry_probes_per_game"] == 512
    for branch in prepared["branches"].values():
        assert branch["selected"] > 0 and branch["ended_before_window"] > 0
        assert branch["example"] is None and branch["preparation_incomplete"] > 0

    def forbidden(*_args, **_kwargs):
        pytest.fail("proof, engine, or provider on private read")

    with monkeypatch.context() as read:
        read.setattr(proof_evaluate, "skewer_prevention_evaluate", forbidden)
        read.setattr(kernel, "assess", forbidden)
        read.setattr(kernel, "verify", forbidden)
        read.setattr(chess.engine.SimpleEngine, "popen_uci", forbidden)
        read.setattr(httpx.Client, "send", forbidden)
        read.setattr(mastery, "update_mastery", forbidden)
        read.setattr(objective_worker, "process", forbidden)
        read.setattr(sys, "argv", [*args, *extra])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            profile_cli.main()
        shown = json.loads(output.getvalue())["public_preparation"]
        assert shown["skewer_prevention_status"] == "prepared"
        assert shown["branches"] == prepared["branches"]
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
        route = "/repertoire/games/1/openings/1/profile"
        assert client.get(route, base_url="https://coach.invalid").status_code == 403
        query = {
            "reference": "recent",
            "alternative": "g1f3",
            "proof_kind": "skewer_prevention",
            "fork_window": "continuation",
        }
        page = client.get(
            route,
            query_string=query,
            base_url="https://coach.invalid",
            headers={"Tailscale-User-Login": "fixture"},
        )
        assert page.status_code == 200 and b"Prepared named skewer prevention" in page.data
        assert page.data.count(b"No worked example") == 2

        # The original read deadline and source version still apply after encoding.
        from types import SimpleNamespace

        import chess_coach.opening_public_skewer_prevention_output as output_module

        real_encode = output_module.encode
        with read.context() as late:

            def encode_late(*values):
                result = real_encode(*values)
                late.setattr(output_module, "time", SimpleNamespace(monotonic=lambda: float("inf")))
                return result

            late.setattr(output_module, "encode", encode_late)
            output = io.StringIO()
            with (
                contextlib.redirect_stdout(output),
                pytest.raises(SystemExit, match="Opening profile unavailable"),
            ):
                profile_cli.main()
            assert output.getvalue() == ""
        with read.context() as late:
            late.setattr(output_module, "time", SimpleNamespace(monotonic=lambda: float("inf")))
            late_page = client.get(
                route,
                query_string=query,
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "fixture"},
            )
            assert late_page.status_code == 503

        # Isolate the intentional external-writer race from the original read-only fixture.
        race_db = root / ".runtime" / "data" / "synthetic-output-race.sqlite"
        original_connection = sqlite3.connect(db_path)
        race_connection = sqlite3.connect(race_db)
        try:
            original_connection.backup(race_connection)
        finally:
            original_connection.close()
            race_connection.close()

        def encode_stale(*values):
            result = real_encode(*values)
            with sqlite3.connect(race_db) as writer:
                writer.execute("UPDATE games SET result=? WHERE id=1", ("0-1",))
            return result

        with read.context() as changed:
            changed.setenv("CHESS_DB", str(race_db))
            changed.setattr(output_module, "encode", encode_stale)
            output = io.StringIO()
            with (
                contextlib.redirect_stdout(output),
                pytest.raises(SystemExit, match="Opening profile unavailable"),
            ):
                profile_cli.main()
            assert output.getvalue() == ""

        broadcast = client.get(
            route,
            query_string={**query, "reference": "broadcast"},
            base_url="https://coach.invalid",
            headers={"Tailscale-User-Login": "fixture"},
        )
        assert broadcast.status_code == 200
        assert b"Prepared named skewer prevention" not in broadcast.data
        assert b"Public source example" not in broadcast.data
        with read.context() as bounded:
            import chess_coach.opening_public_skewer_prevention_output as output_module

            bounded.setattr(output_module, "MAX_BYTES", 1)
            with pytest.raises(SystemExit, match="Opening profile unavailable"):
                profile_cli.main()
            assert (
                client.get(
                    route,
                    query_string=query,
                    base_url="https://coach.invalid",
                    headers={"Tailscale-User-Login": "fixture"},
                ).status_code
                == 413
            )
        original = prefix_path.read_bytes()
        before_slots = {
            path: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in planning.glob("opening-public-proof-*.json")
        }
        prefix_path.chmod(0o600)
        try:
            with prefix_path.open("r+b") as stream:
                stream.write(bytes([original[0] ^ 1]))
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
            assert b"No current skewer-prevention preparation" in stale.data
        finally:
            with prefix_path.open("r+b") as stream:
                stream.write(original[:1])
            prefix_path.chmod(0o400)
        assert before_slots == {
            path: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in planning.glob("opening-public-proof-*.json")
        }
