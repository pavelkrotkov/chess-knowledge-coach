"""Cross-check owned timing links with the actual authenticated receipt page."""

import re
from datetime import datetime, timedelta
from types import SimpleNamespace

from chess_coach.material_detector import process_decision
from chess_coach.objective_capture_contract import TARGET_VERSION
from chess_coach.objective_fork_contract import MISS_VERSION
from chess_coach.objective_worker import process
from chess_coach.unified_session_events import submit
from chess_coach.unified_sessions import start
from tests.capture_certificate_fixture import certify, project
from tests.objective_fork_support import SUBJECT, owned_fork
from tests.scheduled_review_cases import START, client_for
from tests.test_material_pipeline import LEARNER, make_game


def _complete(db, owner, source, version, moves, patch):
    # All session and training clock aliases now agree. Return exactly at
    # the first real due so stricter scheduling guards also admit the retry.
    when = START
    clock = SimpleNamespace(now=lambda tz: when)
    patch.setattr("chess_coach.training.datetime", clock)
    patch.setattr("chess_coach.unified_session_state.datetime", clock)

    # The objective worker produces both immutable completions. No fixture
    # supplies a due, a grade or a synthetic link to a scheduler attempt.
    for index, move in enumerate(moves):
        name = f"owned-{index}"
        start(
            db,
            attempt_id=name,
            subject=owner,
            source_type="own-game",
            version=version,
            key=str(source),
            training=True,
        )
        when += timedelta(seconds=1)
        submit(db, name, owner, event_id="answer", move=move)
        when += timedelta(seconds=1)
        assert process(db, owner)["processed"] == 1
        when = datetime.fromisoformat(
            db.connection.execute("SELECT due FROM training_items").fetchone()[0]
        )


def _capture(path, root, patch):
    db = make_game(path, patch)
    source = process_decision(db, 1, LEARNER)["evidence_ids"][0]
    certify(db, LEARNER, root)
    _complete(db, LEARNER, source, TARGET_VERSION, ("d1d4", "e1f1"), patch)
    return db, LEARNER, source, "Capture"


def _fork(path, root, patch):
    db, source = owned_fork(path, patch, "f6g5")
    _complete(db, SUBJECT, source, MISS_VERSION, ("b5d6", "b5d6"), patch)
    return db, SUBJECT, source, "Fork"


def _check(db, owner, source, family, change):
    read = client_for(db.path, owner, db.capture_root)
    before = db.connection.execute("PRAGMA data_version").fetchone()[0]
    page = read()
    assert f"{family} ·" in page and "1 comparable completion" in page
    links = re.findall(r'href="(/unified/owned-[01])"', page)
    assert links == ["/unified/owned-1", "/unified/owned-0"]
    for link in links:
        assert "Next review:" in read(link)
    assert db.connection.execute("PRAGMA data_version").fetchone()[0] == before
    # Change only the original game evidence. Both saved completions stay
    # in the inspected denominator, but neither receipt is safe to link.
    db.connection.execute(f"UPDATE evidence_mappings SET {change} WHERE id=?", (source,))
    db.connection.commit()
    page = read()
    assert "2 unknown" in page and "/unified/owned-" not in page
    for link in links:
        read(link, 404)


def owned(tmp_path, monkeypatch):
    from tests.scheduled_review_priority import priority

    priority(tmp_path, monkeypatch)

    # A longer game can exceed the allowance on its own. With only one
    # exercise there is no alternate order to offer.
    with monkeypatch.context() as patch:
        db, source = owned_fork(tmp_path / "longer.sqlite", patch, "f6g5", with_history=True)
        try:
            _complete(db, SUBJECT, source, MISS_VERSION, ("b5d6", "b5d6"), patch)
            page = client_for(db.path, SUBJECT)()
            assert "The lookup limit prevented some checks" in page
            assert "2 unknown" in page and "/unified/" not in page and "check_first" not in page
        finally:
            db.close()

    # Each mutation starts from independent source, certificate and history
    # files. Keep the fake analysis engine scoped to the current example.
    for case, change in (
        (_capture, "outcome='success'"),
        (_fork, "outcome='success'"),
        (_fork, "human_validated=1"),
    ):
        label = case.__name__ + "-" + change.split("=")[0]
        root, path = project(tmp_path, label)
        with monkeypatch.context() as patch:
            try:
                db, owner, source, family = case(path, root, patch)
                try:
                    _check(db, owner, source, family, change)
                finally:
                    db.close()
            except Exception as exc:
                raise AssertionError(label) from exc
