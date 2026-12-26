"""Keep coexisting CLI names distinct across URL, HTML and session boundaries."""

import re
from html import unescape
from urllib.parse import urlsplit

from tests.fork_defense_schedule import MOVE, browser, count, forms, get, post
from tests.fork_execution_support import _launch
from tests.objective_fork_support import SUBJECT


def identities(db):
    # These names would collide under path normalization, extra unquoting,
    # Unicode normalization or an in-band encoding prefix.
    names = {
        "round/1",
        "/round/1",
        "round%2F1",
        "round/./1",
        ".",
        "..",
        "../round/1",
        "defenses/resume",
        "by-id",
        "726f756e642f31",
        "é",
        "e\u0301",
        '♞ ?step=2&x=+"#%',
        "\\round\\1",
        "line\r\nbreak",
        "♞" * 256,
        "start",
    }
    for name in names:
        _launch(db, name, training=False)
    client = browser(db, SUBJECT)
    page = get(client, "/library")
    paths = [unescape(href) for href in re.findall(r'<a href="([^"]+)">Resume own-game', page)]
    assert len(set(paths)) == len(names)
    before = db.connection.execute("PRAGMA data_version").fetchone()[0]
    found = dict(_read(client, path) for path in paths)
    assert found.keys() == names
    assert found["by-id"] == "/unified/by-id"
    _legacy(client, found)
    assert db.connection.execute("PRAGMA data_version").fetchone()[0] == before
    _switch(db, client, found)


def _read(client, path):
    # Do not derive the expected identity from the URL codec. Use the form
    # actually offered to the learner on this page.
    assert urlsplit(path).path == path and path.startswith("/unified/")
    assert not set(path.split("/")[1:]) & {"", ".", ".."}
    (answer,) = forms(get(client, path), MOVE)
    if "encoded_attempt" in answer:
        return bytes.fromhex(answer["encoded_attempt"]).decode(), path
    return answer["attempt"], path


def _legacy(client, found):
    # The original percent-literal and Unicode bookmarks still work.
    for path, name in (("/unified/round%252F1", "round%2F1"), ("/unified/%C3%A9", "é")):
        assert _read(client, path)[0] == name
    assert found["defenses/resume"] != "/unified/defenses/resume"
    for bad in ("zz", "abc", "ff", "2F", "62792d6964", "41" * 257):
        get(client, "/unified/by-id/" + bad, 404)


def _switch(db, client, found):
    (old,) = forms(get(client, found["round/1"]), MOVE)
    get(client, found["round%2F1"])
    post(client, MOVE, old | {"move": "b5c7"}, 409)
    assert count(db, "unified_session_events") == 0
    # Hidden form values containing a newline need a browser-safe field.
    url = found["line\r\nbreak"]
    (fresh,) = forms(get(client, url), MOVE)
    assert post(client, MOVE, fresh | {"move": "b5c7"}) == url
    assert (
        db.connection.execute("SELECT attempt_id FROM objective_requests").fetchone()[0]
        == "line\r\nbreak"
    )
