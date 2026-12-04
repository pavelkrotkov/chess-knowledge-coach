"""Bound the exact cheap-analysis rows consumed by source currentness."""

from .opening_queue_files import MAX_BYTES

MAX_TOTAL = 2 * 1024 * 1024
MAX_FIELD = 1024


def _length(column, limit):
    return f"coalesce(length(substr(CAST({column} AS BLOB),1,{limit + 1})),0)"


def _lines(db, run_id, game_id, position_id, limit):
    columns = (
        "semantics",
        "decision_fen",
        "score_pov",
        "root_move",
        "score_kind",
        "score_bound",
        "wdl_json",
        "pv",
    )
    sizes = [_length("l." + name, MAX_BYTES) for name in columns]
    total = "+".join(sizes)
    too_large = " OR ".join(f"{size}>{MAX_BYTES}" for size in sizes)
    invalid = "p.game_id IS NULL OR p.game_id<>?"
    args = [game_id]
    if position_id is not None:
        invalid += " OR l.position_id<>?"
        args.append(position_id)
    row = db.connection.execute(
        f"SELECT count(*),coalesce(sum({total}),0),"
        f"coalesce(max(CASE WHEN {invalid} OR {too_large} THEN 1 ELSE 0 END),0) "
        "FROM decision_analysis_lines l LEFT JOIN positions p ON p.id=l.position_id "
        "WHERE l.run_id=?",
        (*args, run_id),
    ).fetchone()
    return row[0] <= limit and row[1] <= MAX_TOTAL and not row[2]


def _run(db, run_id, game_id, position_id, limit):
    fields = (
        "engine",
        "engine_version",
        "config_json",
        "binary_path",
        "binary_version",
        "nnue",
        "compatibility_json",
        "created_at",
    )
    tests = " OR ".join(f"{_length(field, MAX_BYTES)}>{MAX_BYTES}" for field in fields)
    row = db.connection.execute(
        "SELECT game_id,(" + tests + ") FROM analysis_runs WHERE id=?", (run_id,)
    ).fetchone()
    if not row or row[0] != game_id or row[1]:
        return False
    visible = db.connection.execute(
        "SELECT id FROM analysis_runs_read WHERE id=? AND game_id=?", (run_id, game_id)
    ).fetchone()
    return bool(visible and _lines(db, run_id, game_id, position_id, limit))
