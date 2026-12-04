"""Bound the saved analysis checkpoint before its full row is read."""

from .opening_branch_target_analysis_bounds import _length
from .opening_queue_files import MAX_BYTES


def _stage(db, game_id):
    fields = ("input_hash", "status", "detail", "output_hash", "updated_at")
    tests = " OR ".join(f"{_length(field, MAX_BYTES)}>{MAX_BYTES}" for field in fields)
    return db.connection.execute(
        "SELECT output_id FROM pipeline_stages WHERE game_id=? AND stage='analysis' AND NOT ("
        + tests
        + ")",
        (game_id,),
    ).fetchone()
