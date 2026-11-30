"""Run one conditional native upgrade during reviewed offline maintenance."""

import argparse
import json
import sqlite3
import subprocess
import zlib

from .native_upgrade_execute import execute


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
        "tool-commit",
    ):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--witness-fsynced", action="store_true")
    parser.add_argument("--acknowledge-offline-maintenance", action="store_true")
    parser.add_argument("--max-page-count", type=int)
    args = parser.parse_args()
    try:
        report = execute(args)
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
    ) as error:
        report = {
            "status": "refused",
            "activation_allowed": False,
            "error_type": type(error).__name__,
        }
    print(json.dumps(report, sort_keys=True))
    return 0 if report["status"] == "verified" else 1


if __name__ == "__main__":
    raise SystemExit(main())
