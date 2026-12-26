"""Run the receipt's current-source check inside the shared read allowance."""

from copy import copy

from .capture_certificate_paths import paths
from .opening_study_source import fingerprint
from .unified_source_current import require_current


class _Rows(list):
    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return self


def _width(sql):
    # Account for joins, correlated keys and the backing tables of the
    # two compact provenance views, even when the lookup misses.
    return (
        sql.count("FROM ")
        + sql.count("JOIN ")
        + 2 * sql.count("analysis_runs_read")
        + sql.count("detector_runs_read")
    )


class _SourceReads:
    """Reuse identical resolver reads only within this source and snapshot."""

    def __init__(self, points):
        self.points = points
        self.cache = {}
        self.positions = {}

    @property
    def in_transaction(self):
        # Nested resolvers must see the publication reader's actual snapshot.
        return self.points.db.connection.in_transaction

    def execute(self, sql, params=()):
        self.points.check()
        key = (" ".join(sql.split()), tuple(params))
        if key not in self.cache:
            self.cache[key] = self._read(*key)
        return self.cache[key]

    def _reserve(self, sql, params):
        # Two existing resolver probes lack a reverse index. Bound their
        # inputs too, including the cost of proving that they fit.
        if "FROM deep_analysis_attempts a WHERE a.analysis_run_id" in sql:
            self._reserve_scan("deep_analysis_attempts", 1)
        if "FROM deep_analysis_current c JOIN" in sql:
            self._reserve_scan("deep_analysis_current", 4)
        if "FROM positions WHERE game_id=? LIMIT 1 OFFSET" in sql:
            # A large OFFSET would walk past the allowance before the
            # resolver fetches the game. Prove the size from a capped prefix.
            self._reserve_scan("positions WHERE game_id=?", 1, params[:1])
        if "COUNT(*) FROM positions p" in sql:
            # Checkpoint validation probes outputs and both analysis roles
            # per position. The game rows have already been bounded.
            self.points.charge(3 * self.positions[params[0]])

    def _reserve_scan(self, table, width, params=()):
        points = self.points
        points.charge(1)
        limit = points.remaining // (width + 1) + 1
        rows = points.db.connection.execute(
            f"SELECT 1 FROM {table} LIMIT ?", (*params, limit)
        ).fetchall()
        # Even an oversized probe spends the keys it actually inspected.
        points.charge(len(rows))
        points.charge(len(rows) * width)

    def _read(self, sql, params):
        if not sql.startswith("SELECT "):
            raise ValueError("unexpected source statement")
        self._reserve(sql, params)
        points = self.points
        width = _width(sql)
        points.charge(width)
        limit = 1 + points.remaining // width
        # Include a boundary row within the allowance. Never pass truncated
        # facts, review history or game inputs to a currentness check.
        query = f"SELECT * FROM ({sql}) LIMIT ?"
        rows = points.db.connection.execute(query, (*params, limit)).fetchall()
        points.charge(width * max(0, len(rows) - 1))
        if len(rows) == limit:
            points.limited = True
            raise ValueError("incomplete source")
        if "FROM positions WHERE game_id=? ORDER BY ply" in sql:
            self.positions[params[0]] = len(rows)
        return _Rows(rows)


def current(points, row):
    # Use the actual receipt validator. This includes certificate identity,
    # current review status, detector outcome, replay and snapshot equality.
    db = copy(points.db)
    db.connection = _SourceReads(points)
    if row["objective"] == "capture_named_target":
        selected = paths(db, db.capture_root, row["subject"], int(row["source_key"]))
        points.certificates.append((selected, fingerprint(selected)))
    require_current(db, row)
    points.check()


def recheck(points):
    for selected, before in points.certificates:
        points.check()
        if fingerprint(selected) != before:
            raise ValueError("capture certificate changed")
