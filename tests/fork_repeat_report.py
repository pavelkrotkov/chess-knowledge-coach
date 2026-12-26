"""Read the private progress page without mutating the practice history."""

from chess_coach.web import create_app
from tests.objective_fork_support import SUBJECT

BASE = "https://coach.invalid"
URL = "/plan/forks/progress"
GAME = "One opportunity in a different game"


def _page(path, root, subject=SUBJECT):
    app = create_app(
        db_path=path,
        subject=subject,
        actor="fixture",
        corpus="progress",
        login="fixture",
        origin=BASE,
        project_root=root,
    )
    client = app.test_client()
    assert client.get(URL, base_url=BASE).status_code == 403
    response = client.get(URL, base_url=BASE, headers={"Tailscale-User-Login": "fixture"})
    assert response.status_code == 200
    return response.get_data(as_text=True)


def _render(db, root):
    # Flask opens a second connection. Track its commits as well as writes
    # on the fixture connection, including writes that later roll back.
    conn = db.connection
    before = conn.execute("PRAGMA data_version").fetchone()[0], conn.total_changes
    page = _page(db.path, root)
    assert before == (conn.execute("PRAGMA data_version").fetchone()[0], conn.total_changes)
    return page


def outcome(page, case):
    # A verified pair and a claim about review timing have different
    # requirements. An assisted start never counts as a graded attempt.
    assert ("Same position" in page) == (case in {"due", "early", "fraction", "help"}), case
    assert ("owned-first" in page) == (case not in {"help", "intervening", "imprecise"})
    if case == "help":
        assert "2 of 2 successful" in page and "/unified/after-retry" in page
    if case == "fraction":
        assert "12:01:02.123456+00:00" in page
        assert "1 proved opportunity" in page and GAME not in page


def timing(page, case):
    # Only the malformed offset loses the pair. Overlapping timestamps
    # must retain both receipts without claiming an on-time review.
    if case == "early":
        assert "Same position" not in page
    else:
        assert "/unified/owned-first" in page and "/unified/owned-repeat" in page
    if case == "micro_early":
        assert "started before the saved review time" in page
    if case in {"pending", "tie", "settled_tie", "late"}:
        assert "review timing is uncertain" in page and GAME not in page
