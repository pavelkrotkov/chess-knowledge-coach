"""Exercise repeat-report boundaries with independent, synthetic saved grades."""

import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from chess_coach import unified_capture_completion
from chess_coach.fork_repeat_grade import instant
from chess_coach.ingest import ingest_pgn
from tests import objective_fork_support
from tests.fork_repeat_coverage import _aliases, _coverage, _empty_roots
from tests.fork_repeat_reads import fixed_pair
from tests.fork_repeat_report import _render as _render
from tests.fork_repeat_report import timing
from tests.fork_repeat_workflow import START, _practice, case_patch
from tests.objective_fork_support import owned_fork

ORIGIN = START.replace(microsecond=123456)
DUE = "2025-01-01T12:01:01.123456+00:00"


@contextmanager
def _pair(root, patch, case="due"):
    def imported(db, raw):
        return ingest_pgn(db, '[GameId "abcd1234ABCD"]\n' + raw)

    data = root / ".runtime" / "data"
    data.mkdir(parents=True)
    patch.setattr(objective_fork_support, "ingest_pgn", imported)
    db, evidence = owned_fork(data / "pair.sqlite", patch, "f6g5")
    try:
        _practice(db, evidence, patch, case, root, origin=ORIGIN)
        yield db
    finally:
        db.close()


def _saved_time(root, patch, case, replacement=None):
    saved = []

    def serialize(record, **kwargs):
        if "due" in record and not saved:
            saved.append(record["due"])
            if replacement:
                record = dict(record, due=replacement)
        return json.dumps(record, **kwargs)

    with case_patch(patch, case) as clock:
        clock.setattr(unified_capture_completion, "json", SimpleNamespace(dumps=serialize))
        with _pair(root / case, clock, case) as db:
            assert saved == [DUE]
            page = _render(db, root / case)
            assert ("reviewed when due" in page) == (case in {"due", "offset"})
            timing(page, case)


def _chronology(root, patch):
    for case in ("due", "micro_early", "pending", "tie", "settled_tie", "late"):
        _saved_time(root, patch, case)
    _saved_time(root, patch, "offset", "2025-01-01T06:31:01.123456-05:30")
    # The answer is late but the repeat started 58 seconds early. Alter only
    # the serialized receipt. A permissive parser would normalize this to +3s.
    _saved_time(root, patch, "early", "2025-01-01T13:00:03.123456+00:60")
    assert instant(DUE) == instant("2025-01-01T17:46:01.123456+05:45")
    for zone in ("+00:60", "-01:99", "+24:00", "-99:00"):
        with pytest.raises(ValueError):
            instant(DUE[:-6] + zone)


def regressions(tmp_path, monkeypatch):
    from tests.fork_repeat_admission import controls

    controls(tmp_path / "admission", monkeypatch)
    _chronology(tmp_path / "times", monkeypatch)
    root = tmp_path / "coverage"
    with case_patch(monkeypatch, root.name) as patch, _pair(root, patch) as db:
        _coverage(db, root, patch)
        _empty_roots(db, root)
    root = tmp_path / "aliases"
    with case_patch(monkeypatch, root.name) as patch, _pair(root, patch) as db:
        _aliases(db, root)
        fixed_pair(db)
