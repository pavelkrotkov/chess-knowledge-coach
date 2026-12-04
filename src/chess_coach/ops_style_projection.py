"""Prepare or read a private owned-style projection."""

import argparse
import json
import time

from .style_projection import prepare, read
from .style_projection_size import check


def _encode(value, deadline):
    if time.monotonic() >= deadline:
        return None
    check(value, newline=True)
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def main():
    parser = argparse.ArgumentParser(description="Read a source-current prepared style profile")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--learner", required=True)
    parser.add_argument("--prepare", action="store_true", help="Prepare offline before reading")
    args = parser.parse_args()
    try:
        if args.prepare:
            result = prepare(args.project_root, args.learner)
            encoded = _encode(result, time.monotonic() + 12)
        else:
            encoded = read(args.project_root, args.learner, render=_encode)
        print(encoded or '{"status":"unavailable","refresh":"run with --prepare offline"}')
    except Exception:
        raise SystemExit("Prepared style profile unavailable.") from None


if __name__ == "__main__":
    main()
