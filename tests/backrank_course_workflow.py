"""Exercise selected back-rank course delivery from genuine generated sources."""

import io
import json

import chess
import chess.pgn
import pytest

from chess_coach import back_rank_auto, mate_auto
from chess_coach.db import Database
from chess_coach.evidence_review import review_evidence
from chess_coach.ingest import ingest_pgn
from chess_coach.pipeline_config import PipelineConfig
from chess_coach.pipeline_inputs import engine_identity, game_input
from chess_coach.pipeline_work import run_analysis
from chess_coach.related_capture_position import prompt_key
from chess_coach.study_pgn_verify import matches
from chess_coach.tactical_course import build
from chess_coach.tactical_course_budget import Budget
from chess_coach.tactical_course_choice import from_pairs, normalize
from chess_coach.tactical_course_contract import (
    CONTRACTS,
    DEFAULT_BACKRANK_VERSION,
    MIXED_BACKRANK_VERSION,
    MIXED_SELECTED_VERSION,
    NAMED,
    SELECTED,
    SELECTED_BACKRANK_VERSION,
    pairs_for,
)
from chess_coach.tactical_course_offer_read import offered
from chess_coach.tactical_course_request import enqueue
from chess_coach.tactical_course_worker import run as prepare
from chess_coach.tactical_exposure_check import check as exposure
from chess_coach.tactical_study_current import revalidate
from chess_coach.tactical_study_preview import preview
from chess_coach.web import create_app
from tests.capture_certificate_fixture import project

SUBJECT = "fixture_learner"
CORPUS = "fixture_backrank"
TAIL = (
    "d4 Bg4 dxe5 Bxf3 Qxf3 dxe5 Bc4 Nf6 Qb3 Qe7 Nc3 c6 "
    "Bg5 b5 Nxb5 cxb5 Bxb5+ Nbd7 O-O-O Rd8 Rxd7 Rxd7 Rd1 "
    "Qe6 Bxd7+ Nxd7 a3 Nb8 Rd8#"
)
HISTORIES = ("e4 e5 Nf3 d6 " + TAIL, "e4 d6 Nf3 e5 " + TAIL)
CANDIDATE = "4kb1r/p2n1ppp/4q3/4p1B1/4P3/1QP5/PP3PPP/2KR4 w k - 0 16"


def sources(db):
    config = PipelineConfig(learner=SUBJECT, engine_path="/usr/games/stockfish", nodes=100)
    engine = engine_identity(config.engine_path)
    evidence = []
    for number, history in enumerate(HISTORIES, 1):
        board = chess.Board()
        for san in history.split():
            board.push_san(san)
        assert len(board.move_stack) == 33 and board.is_checkmate()
        game = chess.pgn.Game.from_board(board)
        game.headers.update(
            Event="Synthetic",
            White=f"fixture_opponent_{number}",
            Black=SUBJECT,
            Result="1-0",
            UTCDate=f"2026.01.0{number}",
            UTCTime="12:00:00",
            WhiteElo="1600",
            BlackElo="1600",
        )
        assert ingest_pgn(db, str(game))["games"] == 1
        game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
        position = db.connection.execute(
            "SELECT id FROM positions WHERE game_id=? AND ply=32", (game_id,)
        ).fetchone()[0]
        assert (
            run_analysis(db, game_id, game_input(db, game_id), config, engine)["status"]
            == "complete"
        )
        mate_auto.process_decision(db, position, SUBJECT)
        back_rank_auto.process_decision(db, position, SUBJECT)
        row = db.connection.execute(
            """SELECT id FROM evidence_mappings WHERE subject=? AND position_id=?
            AND skill=? AND operation=? AND outcome=?""",
            (SUBJECT, position, "back_rank", "prevent", "failure"),
        ).fetchone()
        assert row is not None
        evidence.append(row[0])
    assert len(set(evidence)) == 2
    return evidence


def corpus(db, *, include_fork=False, prefix_forks=False):
    cursor = db.connection.execute(
        "INSERT INTO puzzle_corpora(version,source,checksum,state) VALUES(?,?,?,?)",
        (CORPUS, "synthetic-fixture", "synthetic-checksum", "staging"),
    )
    corpus_id = cursor.lastrowid
    db.connection.execute(
        """INSERT INTO puzzles(puzzle_id,corpus_id,fen,source,solution,rating,
        rating_deviation,themes_json,objective) VALUES(?,?,?,?,?,?,?,?,?)""",
        (
            "fixed_candidate",
            corpus_id,
            CANDIDATE,
            "https://example.invalid",
            "a2a3 h7h6",
            1600,
            80,
            "[]",
            "unknown",
        ),
    )
    db.connection.execute(
        "INSERT INTO puzzle_themes VALUES(?,?,?,?)",
        (corpus_id, "fixed_candidate", "defensiveMove", 1600),
    )
    if include_fork:
        db.connection.execute(
            """INSERT INTO puzzles(puzzle_id,corpus_id,fen,source,solution,rating,
            rating_deviation,themes_json,objective) VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                "fixture-fork",
                corpus_id,
                "r3k3/7p/8/1N6/8/8/6P1/7K b - - 0 1",
                "https://example.invalid",
                "h7h6 b5c7 e8f8 c7a8",
                1200,
                80,
                '["fork"]',
                "unknown",
            ),
        )
        db.connection.execute(
            "INSERT INTO puzzle_themes VALUES(?,?,?,?)", (corpus_id, "fixture-fork", "fork", 1200)
        )
        if prefix_forks:
            # Eight distinct matching positions have a nonzeroing setup; the later fixture is real.
            squares = [
                (black, white)
                for black in (7, 6, 5, 4)
                for white in (2, 3, 4)
                if (black, white) not in {(7, 2), (6, 2)}
            ][:8]
            for index, (black, white) in enumerate(squares):
                board = chess.Board("r7/4k3/8/1N6/8/8/8/7K b - - 0 1")
                board.set_piece_at(chess.square(7, black - 1), chess.Piece(chess.PAWN, chess.BLACK))
                board.set_piece_at(chess.square(6, white - 1), chess.Piece(chess.PAWN, chess.WHITE))
                key = f"nonzero-setup-{index}"
                db.connection.execute(
                    """INSERT INTO puzzles(puzzle_id,corpus_id,fen,source,solution,rating,
                    rating_deviation,themes_json,objective) VALUES(?,?,?,?,?,?,?,?,?)""",
                    (
                        key,
                        corpus_id,
                        board.fen(),
                        "https://example.invalid",
                        "e7e8 b5c7 e8f8 c7a8",
                        1400,
                        80,
                        '["fork"]',
                        "unknown",
                    ),
                )
                db.connection.execute(
                    "INSERT INTO puzzle_themes VALUES(?,?,?,?)", (corpus_id, key, "fork", 1400)
                )
                if index == 0:
                    board.set_piece_at(chess.A8, chess.Piece(chess.QUEEN, chess.BLACK))
                    board.remove_piece_at(chess.G3)
                    board.set_piece_at(chess.G2, chess.Piece(chess.PAWN, chess.WHITE))
                    board.remove_piece_at(chess.H7)
                    board.set_piece_at(chess.H6, chess.Piece(chess.PAWN, chess.BLACK))
                    db.connection.execute(
                        """INSERT INTO puzzles(puzzle_id,corpus_id,fen,source,solution,rating,
                        rating_deviation,themes_json,objective) VALUES(?,?,?,?,?,?,?,?,?)""",
                        (
                            "queen-nonzero",
                            corpus_id,
                            board.fen(),
                            "https://example.invalid",
                            "e7e8 b5c7 e8f8 c7a8",
                            1400,
                            80,
                            '["fork"]',
                            "unknown",
                        ),
                    )
                    db.connection.execute(
                        "INSERT INTO puzzle_themes VALUES(?,?,?,?)",
                        (corpus_id, "queen-nonzero", "fork", 1400),
                    )
    db.connection.execute("UPDATE puzzle_corpora SET state=? WHERE id=?", ("ready", corpus_id))
    db.connection.commit()
    board = chess.Board(CANDIDATE)
    board.push_uci("a2a3")
    return prompt_key(board.fen())


def historical_contracts():
    for kind, (_, required) in CONTRACTS.items():
        if kind in {SELECTED_BACKRANK_VERSION, DEFAULT_BACKRANK_VERSION, MIXED_BACKRANK_VERSION}:
            continue
        pairs = required or [("hanging_piece", "execute")]
        if kind == MIXED_SELECTED_VERSION:
            pairs = [("hanging_piece", "execute"), ("fork", "execute")]
        if kind in NAMED:
            pairs = [("hanging_piece", "execute")]
        saved = [list(pair) for pair in pairs]
        assert list(pairs_for(kind, saved)) == list(pairs)
        if kind in SELECTED:
            assert from_pairs(saved) == list(pairs)
    with pytest.raises(ValueError):
        normalize(["back_rank:prevent"])
    with pytest.raises(ValueError):
        from_pairs([["back_rank", "prevent"]])
    assert pairs_for(SELECTED_BACKRANK_VERSION, [["back_rank", "prevent"]]) == [
        ("back_rank", "prevent")
    ]
    mixed = [["fork", "execute"], ["back_rank", "prevent"]]
    assert pairs_for(MIXED_BACKRANK_VERSION, mixed) == [tuple(pair) for pair in mixed]
    for invalid in (mixed[::-1], mixed[1:], mixed + mixed):
        with pytest.raises(ValueError):
            pairs_for(MIXED_BACKRANK_VERSION, invalid)
    with pytest.raises(ValueError):
        from_pairs(mixed)


def workflow(tmp_path, monkeypatch):
    root, path = project(tmp_path, "backrank-course")
    db = Database(path, capture_root=root)
    db.initialize()
    evidence = sources(db)
    candidate = corpus(db)
    historical_contracts()
    monkeypatch.setenv("CHESS_DB", str(path))
    monkeypatch.setenv("CHESS_SUBJECT", SUBJECT)
    monkeypatch.setenv("CHESS_CORPUS", CORPUS)
    enqueue(db, root, SUBJECT, CORPUS, selected=["back_rank:prevent"])
    prepare(db, SUBJECT, root)
    offer, course = offered(root, path, SUBJECT, CORPUS)
    assert course["kind"] == "local-tactical-course-export-v19"
    assert [chapter["role"] for chapter in course["chapters"]] == [
        "explanation",
        "worked",
        "practice",
    ]
    explain, worked, practice = course["chapters"]
    assert course["patterns"][0]["independent_games"] == 2
    assert explain["source"] == worked["source"] and worked["source"]["evidence_id"] in evidence
    assert practice["source"]["type"] == "corpus" and practice["source"]["key"] == "fixed_candidate"
    assert practice["source"]["binding"]["defense_witness"]
    assert practice["source"]["binding"]["selected_line_indices"]
    assert "allowed a new back-rank mate" in explain["pgn"]
    assert "ungraded" in practice["pgn"].lower()
    for chapter in course["chapters"]:
        game = chess.pgn.read_game(io.StringIO(chapter["pgn"]))
        assert game is not None and not game.errors
        game.headers["ChapterName"] = chapter["title"]
        game.headers["Orientation"] = chapter["orientation"]
        assert matches({**chapter, "name": chapter["title"]}, str(game))
    envelope = json.loads((root / ".runtime/planning" / offer["file"]).read_text())
    assert preview(envelope, offer["hash"])["kind"] == SELECTED_BACKRANK_VERSION
    with revalidate(
        path, envelope, offer["hash"], project_root=root, subject=SUBJECT, corpus=CORPUS
    ) as check:
        check()
    provider = publish_to_local_provider(root, offer, course, monkeypatch)
    app = create_app(
        db_path=path,
        project_root=root,
        subject=SUBJECT,
        actor="fixture",
        corpus=CORPUS,
        login="fixture",
        origin="https://coach.invalid",
    )
    client = app.test_client()
    headers = {"Tailscale-User-Login": "fixture"}

    def deliveries(kind):
        return db.connection.execute(
            """SELECT count(*) FROM tactical_exposures WHERE subject=? AND artifact_hash=?
            AND chapter_index=? AND kind=?""",
            (SUBJECT, offer["hash"], 2, kind),
        ).fetchone()[0]

    assert deliveries("served") == deliveries("download") == 0
    page = client.get(
        "/coaching/tactical-course?chapter=2", base_url="https://coach.invalid", headers=headers
    )
    assert page.status_code == 200 and b"Practice a back-rank defense" in page.data
    assert b"Ungraded rehearsal" in page.data and deliveries("served") > 0
    download = client.get(
        "/coaching/tactical-course?download=1&version=" + offer["hash"],
        base_url="https://coach.invalid",
        headers=headers,
    )
    assert download.status_code == 200 and practice["pgn"].encode() in download.data
    assert deliveries("download") > 0 and exposure(db, SUBJECT, candidate) == "provided"
    with revalidate(
        path, envelope, offer["hash"], project_root=root, subject=SUBJECT, corpus=CORPUS
    ) as check:
        check()
    later = build(
        db, SUBJECT, CORPUS, budget=Budget(db, slice_seconds=8.0), selected=["back_rank:prevent"]
    )
    assert [chapter["role"] for chapter in later["preview"]["chapters"]] == [
        "explanation",
        "worked",
    ]
    assert later["preview"]["selection"]["unavailable"]
    recovery_workflow(root, path, db, offer, provider, monkeypatch)
    review_evidence(db, worked["source"]["evidence_id"], decision="reject", actor="fixture")
    with (
        pytest.raises(ValueError),
        revalidate(
            path, envelope, offer["hash"], project_root=root, subject=SUBJECT, corpus=CORPUS
        ),
    ):
        pass
    from chess_coach.tactical_study_session import publish_locked

    before = provider.created, len(provider.uploaded)
    with pytest.raises(ValueError):
        publish_locked(root, root / ".runtime/planning" / offer["file"], offer["hash"])
    assert (provider.created, len(provider.uploaded)) == before
    db.close()
    mixed_workflow(tmp_path, monkeypatch, selected=None)
    mixed_workflow(tmp_path, monkeypatch, selected=["fork:execute", "back_rank:prevent"])


def publish_to_local_provider(root, offer, course, monkeypatch, *, db=None):
    import httpx

    import chess_coach.tactical_study_session as tactical_session
    from chess_coach.study_remote import Remote
    from tests.test_private_study import Provider

    class LocalProvider(Provider):
        def request(self, method, url, **kwargs):
            if httpx.URL(url).path == "/api/account":
                request = httpx.Request(method, url)
                return httpx.Response(
                    200, json={"id": SUBJECT, "username": SUBJECT}, request=request
                )
            url = str(url).replace(f"/api/study/by/{SUBJECT}", "/api/study/by/learner")
            return super().request(method, url, **kwargs)

    provider = LocalProvider()
    provider.owner = SUBJECT
    provider.timeout_create = provider.timeout_upload = False
    remote = Remote("fixture-token", SUBJECT, provider)

    def local_publish(_database, intent, prepared, *, action, check=None):
        return action(remote, intent, prepared)

    monkeypatch.setattr("chess_coach.study_anonymous.request", provider.anonymous)
    monkeypatch.setattr(tactical_session, "_publish", local_publish)
    path = root / ".runtime/planning" / offer["file"]
    if db is None:
        tactical_session.prepare_locked(root, path, offer["hash"])
        tactical_session.publish_locked(root, path, offer["hash"])
    else:
        from chess_coach.tactical_study_request import enqueue as request_study
        from chess_coach.tactical_study_worker import run as publish_study

        request_study(db, root, SUBJECT, CORPUS, offer["hash"])
        assert publish_study(db, SUBJECT, root)
    assert [item["mode"] for item in provider.uploaded] == ["conceal"] * len(course["chapters"])
    for chapter, upload in zip(course["chapters"], provider.uploaded, strict=True):
        assert matches({**chapter, "name": upload["name"]}, provider.export())
    return provider


def recovery_workflow(root, old_path, old_db, old_offer, old_provider, monkeypatch):
    import sqlite3

    from chess_coach.opening_queue_location import location
    from chess_coach.tactical_course_offer import PREPARE_SLOT, SLOT, STUDY_SLOT
    from chess_coach.tactical_study_request import enqueue as request_study
    from chess_coach.tactical_study_worker import run as publish_study

    directory = root / ".runtime/planning"
    intent = directory / f"tactical-study-{old_offer['hash']}-intent.json"
    old_export = directory / old_offer["file"]
    with monkeypatch.context() as patch:
        patch.setenv("LICHESS_STUDY_TOKEN", "fixture-token")
        request_study(old_db, root, SUBJECT, CORPUS, old_offer["hash"])
        assert publish_study(old_db, SUBJECT, root)
        slots = [directory / name for name in (PREPARE_SLOT, SLOT, STUDY_SLOT)]
        originals = {slot.name: slot.read_bytes() for slot in slots}
        old_intent, old_export_bytes = intent.read_bytes(), old_export.read_bytes()
        assert json.loads(originals[STUDY_SLOT])["state"] == "complete"
        old_writes = old_provider.created, len(old_provider.uploaded)

        restored_path = old_path.with_name("recovered.sqlite")
        destination = sqlite3.connect(restored_path)
        try:
            old_db.connection.backup(destination)
        finally:
            destination.close()
        restored = Database(restored_path, capture_root=root)
        try:
            assert location(old_db, root, SUBJECT)[1] != location(restored, root, SUBJECT)[1]
            patch.setenv("CHESS_DB", str(restored_path))

            unresolved = json.loads(old_intent)
            unresolved.update(
                study=None,
                create_pending=True,
                complete=False,
                chapters=["new"] * len(unresolved["chapters"]),
            )
            unresolved.pop("tactical_delivery", None)
            intent.write_text(json.dumps(unresolved))
            uncertain_bytes = intent.read_bytes()
            with pytest.raises(ValueError):
                enqueue(restored, root, SUBJECT, CORPUS, selected=["back_rank:prevent"])
            assert [slot.read_bytes() for slot in slots] == list(originals.values())
            assert intent.read_bytes() == uncertain_bytes
            assert not list(directory.glob("tactical-recovery-*.json"))
            assert (old_provider.created, len(old_provider.uploaded)) == old_writes
            intent.write_bytes(old_intent)

            enqueue(restored, root, SUBJECT, CORPUS, selected=["back_rank:prevent"])
            for slot in slots:
                copies = list(directory.glob(f"tactical-recovery-{slot.stem}-*.json"))
                assert len(copies) == 1 and copies[0].read_bytes() == originals[slot.name]
            assert old_export.read_bytes() == old_export_bytes and intent.read_bytes() == old_intent
            prepare(restored, SUBJECT, root)
            fresh_offer, fresh_course = offered(root, restored_path, SUBJECT, CORPUS)
            assert fresh_offer["database"] != old_offer["database"]
            assert [chapter["role"] for chapter in fresh_course["chapters"]] == [
                "explanation",
                "worked",
            ]
            assert fresh_course["selection"]["unavailable"]
            new_provider = publish_to_local_provider(
                root, fresh_offer, fresh_course, patch, db=restored
            )
            new_intent = directory / f"tactical-study-{fresh_offer['hash']}-intent.json"
            new_receipt = new_intent.read_bytes()
            assert json.loads(new_receipt)["complete"] is True
            assert intent.read_bytes() == old_intent and old_export.read_bytes() == old_export_bytes
            assert (old_provider.created, len(old_provider.uploaded)) == old_writes

            same_path = old_path.with_name("recovered-again.sqlite")
            destination = sqlite3.connect(same_path)
            try:
                restored.connection.backup(destination)
            finally:
                destination.close()
            restored.close()
            restored_path.unlink()
            assert not restored_path.exists()
            same = Database(same_path, capture_root=root)
            try:
                patch.setenv("CHESS_DB", str(same_path))
                enqueue(same, root, SUBJECT, CORPUS, selected=["back_rank:prevent"])
                prepare(same, SUBJECT, root)
                same_offer, _ = offered(root, same_path, SUBJECT, CORPUS)
                assert same_offer["hash"] == fresh_offer["hash"]
                assert same_offer["database"] != fresh_offer["database"]
                before_writes = new_provider.created, len(new_provider.uploaded)
                request_study(same, root, SUBJECT, CORPUS, same_offer["hash"])
                assert publish_study(same, SUBJECT, root)
                assert json.loads((directory / STUDY_SLOT).read_text())["state"] == "complete"
                assert new_intent.read_bytes() == new_receipt
                assert (new_provider.created, len(new_provider.uploaded)) == before_writes
            finally:
                same.close()
        finally:
            restored.close()


def fork_sources(db, monkeypatch, *, distinct=False):
    import sys

    import chess.engine

    from chess_coach.fork_detector import process_decision
    from tests.test_fork_pipeline import Engine

    config = PipelineConfig(
        learner=SUBJECT, engine_path=sys.executable, nodes=100, deep_enabled=False
    )
    evidence = []
    with monkeypatch.context() as engine:
        engine.setattr(chess.engine.SimpleEngine, "popen_uci", lambda _: Engine())
        identity = engine_identity(config.engine_path)
        for day in (3, 4):
            placement = "q3k3" if distinct and day == 4 else "r3k3"
            board = chess.Board(f"{placement}/7p/8/1N6/8/8/6P1/7K w - - 0 1")
            game = chess.pgn.Game.from_board(board)
            game.headers.update(
                White=SUBJECT,
                Black="fixture_opponent",
                Result="*",
                UTCDate=f"2026.01.0{day}",
                UTCTime="12:00:00",
            )
            game.add_variation(board.parse_uci("h1g1")).add_variation(chess.Move.from_uci("e8f8"))
            assert ingest_pgn(db, str(game))["games"] == 1
            game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
            position = db.connection.execute(
                "SELECT id FROM positions WHERE game_id=? AND ply=1", (game_id,)
            ).fetchone()[0]
            assert (
                run_analysis(db, game_id, game_input(db, game_id), config, identity)["status"]
                == "complete"
            )
            result = process_decision(db, position, SUBJECT)
            assert result["outcome"] == "failure"
            evidence.append(result["evidence_ids"][0])
    return evidence


def old_requests(db, root):
    from chess_coach.opening_queue_files import read
    from chess_coach.opening_queue_location import location
    from chess_coach.opening_queue_lock import lock
    from chess_coach.opening_queue_write import write
    from chess_coach.tactical_course_offer import PREPARE_SLOT
    from chess_coach.tactical_course_request import (
        BACKRANK_VERSION,
        DEFAULT_BACKRANK_VERSION,
        SELECTED_VERSION,
        VERSION,
    )

    enqueue(db, root, SUBJECT, CORPUS)
    directory, _ = location(db, root, SUBJECT)
    slot = directory / PREPARE_SLOT
    with lock(directory):
        item = read(slot)
        assert item["version"] == DEFAULT_BACKRANK_VERSION
        item["version"] = VERSION
        write(slot, item)
    with pytest.raises(ValueError):
        enqueue(db, root, SUBJECT, CORPUS)
    assert read(slot) == item
    prepare(db, SUBJECT, root)
    assert read(slot)["state"] == "complete"
    assert offered(root, db.path, SUBJECT, CORPUS)[1]["kind"] == "local-tactical-course-export-v17"
    enqueue(db, root, SUBJECT, CORPUS, selected=["fork:execute"])
    assert read(slot)["version"] == SELECTED_VERSION
    prepare(db, SUBJECT, root)
    assert read(slot)["state"] == "complete"
    old_offer, old_course = offered(root, db.path, SUBJECT, CORPUS)
    assert old_course["kind"] == "local-tactical-course-export-v12"
    old_path = root / ".runtime/planning" / old_offer["file"]
    old_bytes = old_path.read_bytes()
    enqueue(db, root, SUBJECT, CORPUS, selected=["back_rank:prevent"])
    assert read(slot)["version"] == BACKRANK_VERSION
    prepare(db, SUBJECT, root)
    assert read(slot)["state"] == "complete"
    assert offered(root, db.path, SUBJECT, CORPUS)[1]["kind"] == "local-tactical-course-export-v19"
    return old_offer, old_path, old_bytes


def mixed_workflow(tmp_path, monkeypatch, *, selected):
    from chess_coach.opening_queue_files import read
    from chess_coach.opening_queue_location import location
    from chess_coach.tactical_course_offer import PREPARE_SLOT
    from chess_coach.tactical_course_request import (
        DEFAULT_BACKRANK_VERSION as DEFAULT_REQUEST_VERSION,
    )
    from chess_coach.tactical_course_request import MIXED_BACKRANK_VERSION as MIXED_REQUEST_VERSION
    from chess_coach.tactical_export_groups import course_groups
    from chess_coach.tactical_study_session import publish_locked

    root, path = project(tmp_path, "backrank-mixed" if selected else "backrank-default")
    db = Database(path, capture_root=root)
    db.initialize()
    fork_evidence = fork_sources(db, monkeypatch, distinct=selected is not None)
    evidence = sources(db)
    candidate = corpus(db, include_fork=True, prefix_forks=selected is not None)
    monkeypatch.setenv("CHESS_DB", str(path))
    monkeypatch.setenv("CHESS_SUBJECT", SUBJECT)
    monkeypatch.setenv("CHESS_CORPUS", CORPUS)
    if selected is None:
        old_offer, old_path, old_bytes = old_requests(db, root)
    enqueue(db, root, SUBJECT, CORPUS, selected=selected)
    directory, _ = location(db, root, SUBJECT)
    request = read(directory / PREPARE_SLOT)
    assert request["version"] == (MIXED_REQUEST_VERSION if selected else DEFAULT_REQUEST_VERSION)
    if selected:
        assert request["selection"] == ["fork:execute", "back_rank:prevent"]
    if selected:
        import chess_coach.tactical_course_fork_batch as batch

        observed, attempts = [], []
        rounds, chapter = batch._round_robin, batch.chapter

        def watched_rounds(selections):
            for choice, selected_items, raw in rounds(selections):
                observed.append(choice["evidence_id"])
                yield choice, selected_items, raw

        def watched_chapter(*args, **kwargs):
            attempts.append(1)
            return chapter(*args, **kwargs)

        with monkeypatch.context() as watched:
            watched.setattr(batch, "_round_robin", watched_rounds)
            watched.setattr(batch, "chapter", watched_chapter)
            prepare(db, SUBJECT, root)
        assert observed[:2] == [fork_evidence[1], fork_evidence[0]]
        assert len(observed) <= 32 and 1 <= len(attempts) <= 8
    else:
        prepare(db, SUBJECT, root)
    assert read(directory / PREPARE_SLOT)["state"] == "complete"
    offer, course = offered(root, path, SUBJECT, CORPUS)
    if selected is None:
        assert old_path.read_bytes() == old_bytes
        with revalidate(
            path,
            json.loads(old_bytes),
            old_offer["hash"],
            project_root=root,
            subject=SUBJECT,
            corpus=CORPUS,
        ) as check:
            check()
    assert course["kind"] == (
        "local-tactical-course-export-v21" if selected else "local-tactical-course-export-v20"
    )
    kinds = [pattern["kind"] for pattern in course["patterns"]]
    assert kinds.index("back_rank_defense") < kinds.index("fork")
    assert len(course["patterns"]) <= 3 and len(course["chapters"]) <= 9
    for pattern, group in zip(course["patterns"], course_groups(course), strict=True):
        if pattern["kind"] in {"back_rank_defense", "fork"}:
            assert [chapter["role"] for chapter in group] == ["explanation", "worked", "practice"]
            assert pattern["independent_games"] == 2
    if selected:
        from chess_coach.related_capture_assessment import setup
        from chess_coach.related_fork import selection as fork_selection
        from chess_coach.tactical_course_familiar import familiarity
        from chess_coach.tactical_course_thematic_exposure import exposure as course_exposure

        fork_group = course_groups(course)[kinds.index("fork")]
        choice = fork_group[1]["source"]
        assert choice["evidence_id"] == fork_evidence[0]
        assert fork_group[2]["source"]["binding"]["evidence_id"] == fork_evidence[0]
        fork_pattern = course["patterns"][kinds.index("fork")]
        assert fork_pattern["supporting_sources"][0]["evidence_id"] == fork_evidence[0]
        budget = Budget(db, slice_seconds=8.0)
        ranked = fork_selection(
            db,
            SUBJECT,
            choice["evidence_id"],
            CORPUS,
            familiar_data=familiarity(db, SUBJECT, budget),
        )
        assert ranked is not None
        eligible = [
            item
            for item in ranked[3][:32]
            if item["type"] == "corpus"
            and course_exposure(db, SUBJECT, item["prompt_key"], None) == "not_recorded"
        ]
        assert [item["key"] for item in eligible[:8]] == [f"nonzero-setup-{i}" for i in range(8)]
        for item in eligible[:8]:
            with pytest.raises(ValueError):
                setup(db, item["version"], item["key"])
        assert eligible[8]["key"] == fork_group[2]["source"]["key"] == "fixture-fork"
        assert setup(db, eligible[8]["version"], eligible[8]["key"])
    index = next(
        i
        for i, chapter in enumerate(course["chapters"])
        if chapter.get("role") == "practice"
        and chapter["source"].get("binding", {}).get("motif") == "backrank_defense"
    )
    practice = course["chapters"][index]
    assert practice["source"]["key"] == "fixed_candidate"
    assert practice["source"]["binding"]["defense_witness"]
    assert "Ungraded rehearsal" in practice["pgn"]
    envelope = json.loads((root / ".runtime/planning" / offer["file"]).read_text())
    assert preview(envelope, offer["hash"])["kind"] == (
        MIXED_BACKRANK_VERSION if selected else DEFAULT_BACKRANK_VERSION
    )
    with revalidate(
        path, envelope, offer["hash"], project_root=root, subject=SUBJECT, corpus=CORPUS
    ) as check:
        check()
    provider = publish_to_local_provider(root, offer, course, monkeypatch)
    app = create_app(
        db_path=path,
        project_root=root,
        subject=SUBJECT,
        actor="fixture",
        corpus=CORPUS,
        login="fixture",
        origin="https://coach.invalid",
    )
    client = app.test_client()
    headers = {"Tailscale-User-Login": "fixture"}

    def deliveries(kind):
        return db.connection.execute(
            "SELECT count(*) FROM tactical_exposures WHERE subject=? AND artifact_hash=? AND chapter_index=? AND kind=?",
            (SUBJECT, offer["hash"], index, kind),
        ).fetchone()[0]

    assert deliveries("served") == deliveries("download") == 0
    page = client.get(
        f"/coaching/tactical-course?chapter={index}",
        base_url="https://coach.invalid",
        headers=headers,
    )
    assert page.status_code == 200 and b"Practice a back-rank defense" in page.data
    assert b'value="back_rank:prevent"> Defending your back rank</label>' in page.data
    assert b'value="fork:execute"> Finding forks</label>' in page.data
    assert b"select on its own" not in page.data
    assert b"Ungraded rehearsal" in page.data and deliveries("served") > 0
    from tests.native_pair_probe import Forms

    forms = Forms()
    forms.feed(page.get_data(as_text=True))
    assert not any(item.get("source_type") == "own-game" for item in forms.forms)
    fork = course_groups(course)[kinds.index("fork")][1]
    fork_index = course["chapters"].index(fork)
    sessions_before = db.connection.execute("SELECT COUNT(*) FROM unified_sessions").fetchone()[0]
    fork_page = client.get(
        f"/coaching/tactical-course?chapter={fork_index}",
        base_url="https://coach.invalid",
        headers=headers,
    )
    assert (
        db.connection.execute("SELECT COUNT(*) FROM unified_sessions").fetchone()[0]
        == sessions_before
    )
    forms = Forms()
    forms.feed(fork_page.get_data(as_text=True))
    owned_forms = [item for item in forms.forms if item.get("source_type") == "own-game"]
    assert len(owned_forms) == 1
    owned_form = owned_forms[0]
    assert (owned_form["version"], owned_form["key"]) == (
        fork["source"]["version"],
        fork["source"]["key"],
    )
    assert b"Practice this position in the coach" in fork_page.data
    assert b'<form method="post" action="/unified/start">' in fork_page.data
    assert b"Find unfamiliar fork practice" in fork_page.data
    started = client.post(
        "/unified/start",
        data=owned_form,
        base_url="https://coach.invalid",
        headers=headers | {"Origin": "https://coach.invalid"},
    )
    assert started.status_code == 303 and "/unified/" in started.location
    download = client.get(
        "/coaching/tactical-course?download=1&version=" + offer["hash"],
        base_url="https://coach.invalid",
        headers=headers,
    )
    assert download.status_code == 200 and practice["pgn"].encode() in download.data
    assert deliveries("download") > 0 and exposure(db, SUBJECT, candidate) == "provided"
    budget = Budget(db, slice_seconds=8.0 if selected else None)
    later = build(db, SUBJECT, CORPUS, budget=budget, selected=selected)
    assert not any(
        chapter["source"].get("binding", {}).get("motif") == "backrank_defense"
        for chapter in later["preview"]["chapters"]
    )
    assert any(
        item["skill"] == "back_rank" for item in later["preview"]["selection"]["unavailable"]
    )
    worked = course_groups(course)[kinds.index("back_rank_defense")][1]
    assert worked["source"]["evidence_id"] in evidence
    review_evidence(db, worked["source"]["evidence_id"], decision="reject", actor="fixture")
    before = provider.created, len(provider.uploaded)
    with pytest.raises(ValueError):
        publish_locked(root, root / ".runtime/planning" / offer["file"], offer["hash"])
    assert (provider.created, len(provider.uploaded)) == before
    db.close()
