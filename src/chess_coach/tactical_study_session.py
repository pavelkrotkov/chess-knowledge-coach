"""Revalidate and prepare a version-scoped private tactical destination."""

import os
import time
from contextlib import nullcontext
from functools import partial

from .course_paths import paths
from .ops_tactical_study_parts import result as part_result
from .pipeline_network_deadline import network_deadline, suspend
from .study_publisher import publish
from .study_remote import StudyError
from .study_session import _publish, locked
from .tactical_export_input import load
from .tactical_study_current import revalidate
from .tactical_study_destination import prepare
from .tactical_study_intents import intent
from .tactical_study_part import select
from .tactical_study_path import planning as private_planning


def prepare_locked(root, export_path, expected_hash):
    private_planning(root, os.environ["CHESS_SUBJECT"])
    database, planning, _, _ = paths(root, export_path, export_path, output=False)
    with locked(database, planning):
        export = load(root, export_path)
        with revalidate(database, export, expected_hash, project_root=root) as check:
            destination = intent(planning, expected_hash)
            course = select(export["export"], expected_hash, None)
            return _publish(database, destination, course, action=partial(prepare, check=check))


def publish_locked(root, export_path, expected_hash, *, queued=False, part=None):
    private_planning(root, os.environ["CHESS_SUBJECT"])
    database, planning, _, _ = paths(root, export_path, export_path, output=False)
    with locked(database, planning, sync_wait=not queued):
        export = load(root, export_path)
        with revalidate(
            database,
            export,
            expected_hash,
            with_budget=queued,
            project_root=root,
            every_check=part is not None,
        ) as source:
            check = (
                partial(_checked, source.check)
                if queued and part
                else source.check
                if queued
                else source
            )
            course = select(export["export"], expected_hash, part)
            destination = intent(planning, course["course_sha256"])
            timer = (
                network_deadline(max(0.001, source.expires - time.monotonic()))
                if queued
                else nullcontext()
            )
            with timer:
                try:
                    result = _publish(
                        database,
                        destination,
                        course,
                        action=partial(publish, check=check, strict=True),
                        check=check,
                    )
                    return (
                        part_result(result, planning, course, os.environ["CHESS_SUBJECT"])
                        if part
                        else result
                    )
                except ValueError:
                    if not queued:
                        raise
                    raise StudyError("Study publication incomplete") from None


def _checked(check):
    with suspend():
        check()
