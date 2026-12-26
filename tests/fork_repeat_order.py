"""Follow both historical fork receipts in grade order through the private report."""

import re

from chess_coach.web import create_app
from tests.fork_repeat_overlap import history
from tests.fork_repeat_workflow import GAME, _page
from tests.objective_fork_support import SUBJECT


def grade_order(tmp_path, monkeypatch):
    for case, order in (
        ("reverse", "ba"),
        ("lexical", "ab"),
        ("forward", "ab"),
        ("three", "bac"),
        ("manual", "ab"),
        ("cutoff", "ab"),
    ):
        root = tmp_path / case
        try:
            with monkeypatch.context() as patch, history(root, patch, case, order) as db:
                check_report(db, root, case, order)
        except Exception as error:
            error.add_note(f"Overlapping fork starts: {case}, grade order {order}")
            raise


def _state(conn):
    return conn.total_changes, conn.execute("PRAGMA data_version").fetchone()[0]


def check_report(db, root, case, order):
    # Flask opens separate connections. data_version catches writes by those
    # connections while total_changes covers the fixture connection.
    before = _state(db.connection)
    page = _page(db.path, root)
    links = re.findall(r'href="([^"]+)">Attempt [12]</a>', page)
    assert "reviewed when due" not in page
    assert GAME not in page
    if case in {"manual", "cutoff"}:
        assert "No verified pair to show" in page
        assert not links
    else:
        _receipts(db.path, root, page, links, order)
    assert _state(db.connection) == before


def _receipts(path, root, page, links, order):
    assert "review timing is uncertain" in page
    assert links == [f"/unified/{attempt}" for attempt in order[-2:]]
    # Only the first submitted move misses. With three starts the two
    # newest receipts must therefore both record a correct move.
    owner = _client(path, root, SUBJECT)
    foreign = _client(path, root, "another-learner")
    for link in links:
        response = owner(link)
        assert response.status_code == 200
        _verified(response.data, link, order)
        assert foreign(link).status_code == 404


def _verified(data, link, order):
    expected = b"Verified incorrect" if link == f"/unified/{order[0]}" else b"Verified correct"
    assert expected in data
    assert b"Next review" in data


def _client(path, root, subject):
    base = "https://coach.invalid"
    app = create_app(
        db_path=path,
        subject=subject,
        actor="fixture",
        corpus="progress",
        login="fixture",
        origin=base,
        project_root=root,
    )
    client = app.test_client()
    return lambda url: client.get(url, base_url=base, headers={"Tailscale-User-Login": "fixture"})
