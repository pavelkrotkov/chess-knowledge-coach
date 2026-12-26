"""Check literal and encoded identities against the installed receipt routes."""

import json
import re
from datetime import datetime

from flask import url_for

from tests.scheduled_review_cases import _sequence, answer, app_for, client_for


def _due(db, name):
    row = db.connection.execute(
        "SELECT response_json FROM unified_training_completions WHERE attempt_id=?", (name,)
    ).fetchone()
    return json.loads(row[0])["due"]


def _verify(db, names):
    app = app_for(db.path)
    read = client_for(db.path)
    foreign = client_for(db.path, "Timing-Fixture")
    page = read()
    assert "/unified/" not in foreign()
    links = re.findall(r'href="(/unified/[^"]+)"', page)
    assert len(links) == len(names)
    with app.test_request_context("/"):
        expected = [url_for("unified_practice.show_page", attempt=name) for name in names]
    assert links == expected and len(set(links)) == len(set(names))
    for name, link in zip(names, links, strict=True):
        assert "Next review: " + _due(db, name) in read(link)
        foreign(link, 404)
    return page


def _alternate(db):
    # The standalone blueprint has a single segment for an attempt. Check
    # available route shapes independently of the timing filter.
    rules = app_for(db.path).url_map.iter_rules("unified_practice.show_page")
    return any("attempt" not in rule.arguments for rule in rules)


def literal(db, patch):
    key = "round%2F1"
    _sequence(db, patch, key)
    page = _verify(db, ["late", "early", "early", key, key, "initial"])
    assert "3 comparable completions" in page and "0 unknown" in page


def slash(db, patch):
    key = "round/1"
    _sequence(db, patch, key)
    if _alternate(db):
        page = _verify(db, ["late", "early", "early", key, key, "initial"])
        assert "3 comparable completions" in page and "0 unknown" in page
    else:
        page = _verify(db, ["late", "early"])
        assert "1 comparable completion" in page and "2 unknown" in page


def addresses(db, patch):
    key = "round%2F1"
    _sequence(db, patch, key)
    answer(db, patch, "round/1", datetime.fromisoformat(_due(db, "late")))
    extra = ["round/1", "late"] if _alternate(db) else []
    _verify(db, [*extra, "late", "early", "early", key, key, "initial"])
