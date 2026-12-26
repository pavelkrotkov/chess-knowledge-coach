"""Check the real capture branch and its independence from optional timing."""

import sqlite3
from html import unescape


def harder(adaptive, client, headers, attempt, monkeypatch):
    from chess_coach import web_capture_plan

    def interrupted(*args):
        raise sqlite3.OperationalError("synthetic timing read failed")

    # The eligible pair and the attempt come from the original certified workflow.
    target = f"/plan/captures/find-verified?position=1&attempt={attempt}&harder=1"
    assert f'href="{target}"' in unescape(adaptive.get_data(as_text=True))
    with monkeypatch.context() as patch:
        patch.setattr(web_capture_plan, "timing_report", interrupted)
        page = client.get("/plan/captures", base_url="https://coach.invalid", headers=headers)
    assert "Scheduled review timing is temporarily unavailable" in page.get_data(as_text=True)
    assert f'href="{target}"' in unescape(page.get_data(as_text=True))


def capture_pair(db, subject):
    from chess_coach.web_capture_plan import panel, version

    # An assisted retry leaves the first answer as the immediate predecessor.
    before = db.connection.total_changes
    result = panel(db, subject, version(db))
    assert db.connection.total_changes == before and not db.connection.in_transaction
    assert result and result["assisted"] == 1
    (pair,) = result["pairs"]
    assert (pair["family"], pair["prior"], pair["attempt"]) == (
        "Capture",
        "enrolled-exemplar",
        "miss",
    )
