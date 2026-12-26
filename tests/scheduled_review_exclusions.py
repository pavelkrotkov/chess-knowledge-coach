"""Negative controls on real histories. Keep stored receipts immutable."""

import json
from datetime import datetime, timedelta

from chess_coach import scheduled_review_timing, web_capture_plan
from chess_coach.training import review_item
from chess_coach.unified_sessions import start
from tests.scheduled_review_cases import SOURCE, START, answer, client_for


def result(db):
    return web_capture_plan.panel(db, SOURCE["subject"], web_capture_plan.version(db))


def pair(db, patch):
    first = answer(db, patch, "original", START)
    answer(db, patch, "repeat", datetime.fromisoformat(first["due"]), first["item_id"])
    assert result(db)["on_time"] == 1


def intervening(db, patch):
    first = answer(db, patch, "original", START)
    # This real manual review has no unified receipt. Skipping it would
    # incorrectly make the next completion look exactly on time.
    item = first["item_id"]
    review_item(db, item, "good", reviewed_at=START + timedelta(seconds=50))
    answer(db, patch, "repeat", datetime.fromisoformat(first["due"]), item)
    start(db, attempt_id="incomplete", item_id=item, **SOURCE)
    page = result(db)
    assert page["first"] == page["pending"] == page["unknown"] == 1
    assert not page["pairs"]


def tied(db, patch):
    from tests.scheduled_review_bounds import _distractors

    first = answer(db, patch, "original", START)
    answer(db, patch, "repeat", START, first["item_id"])
    answer(db, patch, "later", START + timedelta(hours=1), first["item_id"])
    page = result(db)
    assert not page["pairs"] and not page["first"] and page["unknown"] == 3
    _distractors(db, 98)
    edge = result(db)
    assert edge["cutoff"] and not edge["pairs"]
    assert edge["first"] == 0 and edge["unknown"] == 3
    page = client_for(db.path)()
    assert "3 unknown" in page and "/unified/" not in page


def changed(db, patch):
    pair(db, patch)
    # A mutable due is never a substitute for the saved predecessor due.
    db.connection.execute("UPDATE training_items SET due='2100-01-01T00:00:00+00:00'")
    db.connection.commit()
    assert result(db)["on_time"] == 1
    for field in ("source_ref", "scheduler_version", "scheduler_config_json"):
        original = db.connection.execute(f"SELECT {field} FROM training_items").fetchone()[0]
        db.connection.execute(f"UPDATE training_items SET {field}='changed'")
        db.connection.commit()
        assert not result(db)["pairs"], field
        db.connection.execute(f"UPDATE training_items SET {field}=?", (original,))
        db.connection.commit()
    db.connection.execute("DROP TRIGGER immutable_ready_corpus_update")
    db.connection.execute("UPDATE puzzle_corpora SET checksum='changed' WHERE version='ready-mate'")
    db.connection.commit()
    assert result(db)["unknown"] == 2


def malformed(db, patch):
    pair(db, patch)
    # Damage only the read projection of the real predecessor. Neither side
    # of a broken comparison may yield a link on the private page.
    windows = scheduled_review_timing.windows
    read = client_for(db.path)
    for key in (
        "event_id",
        "policy_version",
        "owner",
        "subject",
        "source_key",
        "item_id",
        "training_attempt_id",
        "response_json",
        "finished_at",
        "request_hash",
    ):

        def damaged(*args, field=key):
            sessions, *rest = windows(*args)
            prior = dict(sessions[-1])
            if field == "response_json":
                legacy = json.loads(prior[field])
                del legacy["due"]
                prior[field] = json.dumps(legacy, sort_keys=True)
            else:
                prior[field] = "different"
            sessions[-1] = prior
            return sessions, *rest

        with patch.context() as scoped:
            scoped.setattr(scheduled_review_timing, "windows", damaged)
            page = read()
            assert "2 unknown" in page and "/unified/" not in page, key
