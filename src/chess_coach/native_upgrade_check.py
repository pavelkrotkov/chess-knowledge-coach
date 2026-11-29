"""Run a read-only native-upgrade inventory without initializing the database."""

import argparse
import json
import sqlite3

from .native_upgrade_memory import ADDRESS_BYTES, HEAP_BYTES, configure
from .native_upgrade_plan import plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("--project-root", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--archive")
    mode.add_argument("--pair-a")
    parser.add_argument("--restored")
    parser.add_argument("--pair-b")
    parser.add_argument("--pair-metadata")
    parser.add_argument("--codec", choices=("gzip", "zstd"), default="gzip")
    args = parser.parse_args()
    pair = (args.pair_a, args.pair_b, args.pair_metadata)
    if any(value is not None for value in pair) and (
        not all(value is not None for value in pair)
        or args.restored is not None
        or args.codec != "gzip"
    ):
        parser.error("pair mode requires --pair-a, --pair-b and --pair-metadata only")
    try:
        configure()
        report = plan(
            args.source,
            args.project_root,
            archive=args.archive,
            restored=args.restored,
            codec=args.codec,
            pair_a=args.pair_a,
            pair_b=args.pair_b,
            pair_metadata=args.pair_metadata,
        )
        report["process_address_limit_bytes"] = ADDRESS_BYTES
        report["sqlite_hard_heap_limit_bytes"] = HEAP_BYTES
    except (OSError, ValueError, MemoryError, TypeError, OverflowError, sqlite3.Error):
        report = {"status": "unknown", "inventory_complete": False}
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
