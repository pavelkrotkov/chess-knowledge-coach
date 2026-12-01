"""Publish one explicit verified tactical export to its private Study."""

import argparse
import json
from pathlib import Path

from .ops_tactical_study_parts import describe_locked
from .tactical_course_deadline import PreviewDeadline
from .tactical_study_session import publish_locked


def main():
    parser = argparse.ArgumentParser(description="Publish a verified private tactical Study")
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--export", required=True, type=Path)
    parser.add_argument("--export-sha256", required=True)
    choices = parser.add_mutually_exclusive_group()
    choices.add_argument("--list-parts", action="store_true")
    choices.add_argument("--part", nargs=3, metavar=("NUMBER", "PART_SHA256", "MANIFEST_SHA256"))
    args = parser.parse_args()
    part = None
    if args.part:
        try:
            part = {
                "number": int(args.part[0]),
                "sha256": args.part[1],
                "manifest_sha256": args.part[2],
            }
        except ValueError:
            parser.error("part number must be an integer")
    try:
        if args.list_parts:
            result = describe_locked(args.project_root, args.export, args.export_sha256)
        else:
            result = publish_locked(args.project_root, args.export, args.export_sha256, part=part)
    except (Exception, PreviewDeadline):
        raise SystemExit(
            "Tactical Study publication incomplete; retain the private intent."
        ) from None
    if args.list_parts or part is not None:
        print(json.dumps(result, sort_keys=True))
    else:
        print("Private tactical Study verified.")


if __name__ == "__main__":
    main()
