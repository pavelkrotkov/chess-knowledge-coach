"""Report read-only conditional capacity for an explicitly restored database."""

import argparse
import json
import sqlite3
import subprocess
import zlib

from .native_upgrade_admission import inspect
from .native_upgrade_memory import ADDRESS_BYTES, HEAP_BYTES, configure
from .native_upgrade_pair import prepare
from .native_upgrade_source import path
from .recovery_copy import pinned


def evaluate(args):
    configure()
    deadline, prepared = prepare(
        args.project_root,
        args.source,
        (args.pair_a, args.pair_b, args.pair_metadata),
        None,
        None,
        "gzip",
    )
    source, root = path(args.source, args.project_root)
    if prepared is None or source != prepared[0][0]:
        raise ValueError("current recovery pair required")
    # The raw descriptor must outlive SQLite POSIX source locks.
    with source.open("rb") as raw, pinned(source, deadline, require_memory=True) as connection:
        connection.execute("PRAGMA query_only=ON")
        result = inspect(connection, raw, source, root, prepared, args, deadline)
    return {
        **result,
        "process_address_limit_bytes": ADDRESS_BYTES,
        "sqlite_hard_heap_limit_bytes": HEAP_BYTES,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    for name in (
        "project-root",
        "pair-a",
        "pair-b",
        "pair-metadata",
        "restore-receipt",
        "receipt-sha256",
        "consent-sha256",
        "allocation-witness",
        "application-commit",
    ):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--witness-fsynced", action="store_true")
    args = parser.parse_args()
    try:
        report = evaluate(args)
    except (
        sqlite3.Error,
        OSError,
        ValueError,
        TimeoutError,
        MemoryError,
        KeyError,
        TypeError,
        EOFError,
        OverflowError,
        RuntimeError,
        subprocess.SubprocessError,
        zlib.error,
    ):
        report = {"status": "unknown", "activation_allowed": False}
    print(json.dumps(report, sort_keys=True))
    return 0 if report["status"] == "conditional" else 1


if __name__ == "__main__":
    raise SystemExit(main())
