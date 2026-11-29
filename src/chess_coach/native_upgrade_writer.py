"""Configure one SQLite writer and run the unchanged native initializer."""

from .db import SCHEMA
from .db_versioning import CURRENT_VERSION, upgrade
from .recovery_gzip_memory import configure as memory_temp


def _settings(connection):
    if connection.execute("PRAGMA cache_spill").fetchone()[0] != 0:
        raise ValueError("writer cache spill unavailable")
    if connection.execute("PRAGMA synchronous").fetchone()[0] != 2:
        raise ValueError("writer synchronous mode unavailable")
    if connection.execute("PRAGMA main.mmap_size").fetchone()[0] != 0:
        raise ValueError("writer mmap mode unavailable")
    if connection.execute("PRAGMA main.locking_mode").fetchone()[0] != "normal":
        raise ValueError("writer locking mode unavailable")
    if connection.execute("PRAGMA journal_mode").fetchone()[0].lower() != "delete":
        raise ValueError("writer rollback journal unavailable")
    if connection.execute("PRAGMA temp_store").fetchone()[0] != 2:
        raise ValueError("writer memory temporary storage unavailable")


def configure(connection, deadline):
    """Apply proof settings before starting the admission read transaction."""
    if CURRENT_VERSION != 42:
        raise ValueError("unsupported native target")
    connection.set_progress_handler(deadline.progress, 1000)
    memory_temp(connection)
    connection.execute("PRAGMA cache_spill=OFF")
    connection.execute("PRAGMA synchronous=FULL")
    connection.execute("PRAGMA main.mmap_size=0")
    _settings(connection)
    connection.execute("PRAGMA query_only=ON")
    connection.execute("BEGIN")
    connection.execute("SELECT count(*) FROM main.sqlite_schema").fetchone()
    deadline.check()


def begin(connection, limit, deadline):
    """End the read pin and enforce the page ceiling on the same writer."""
    # The existing initializer starts its own transaction on this same connection.
    connection.rollback()
    connection.execute("PRAGMA query_only=OFF")
    if connection.execute("PRAGMA query_only").fetchone()[0] != 0:
        raise ValueError("writer read-only mode unavailable")
    _settings(connection)
    result = connection.execute(f"PRAGMA main.max_page_count={limit}").fetchone()
    if result is None or result[0] != limit:
        raise ValueError("writer page limit unavailable")
    if connection.execute("PRAGMA main.max_page_count").fetchone()[0] != limit:
        raise ValueError("writer page limit unavailable")
    deadline.check()
    connection.set_progress_handler(None, 0)


def migrate(connection):
    """Run the original ordered initializer without an extra transaction or callback."""
    upgrade(connection, SCHEMA)


def limit(report, requested):
    low, high = report["page_count"], report["max_page_count"]
    if requested is None:
        return high
    if not low <= requested <= high:
        raise ValueError("requested page ceiling outside admission")
    return requested
