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


def corpus(db):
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
    db.connection.execute("UPDATE puzzle_corpora SET state=? WHERE id=?", ("ready", corpus_id))
    db.connection.commit()
    board = chess.Board(CANDIDATE)
    board.push_uci("a2a3")
    return prompt_key(board.fen())


def historical_contracts():
    for kind, (_, required) in CONTRACTS.items():
        if kind == SELECTED_BACKRANK_VERSION:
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


def publish_to_local_provider(root, offer, course, monkeypatch):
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
    tactical_session.prepare_locked(root, path, offer["hash"])
    tactical_session.publish_locked(root, path, offer["hash"])
    assert [item["mode"] for item in provider.uploaded] == ["conceal"] * 3
    assert matches(
        {**course["chapters"][2], "name": provider.uploaded[2]["name"]}, provider.export()
    )
    return provider
