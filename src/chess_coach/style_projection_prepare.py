"""Prepare a private bounded descriptive style projection offline."""

import time
from datetime import UTC, datetime

from .fact_fingerprint import canonical, digest
from .opening_profile_cli_db import private_database
from .opening_public_proof_files import publish
from .style_projection_budget import Budget, Unavailable
from .style_projection_capture import capture
from .style_projection_contract import PREFIX, PREPARE_SECONDS, READ_SECONDS, VERSION
from .style_projection_contract import key as binding_key
from .style_projection_size import check as check_size
from .tactical_study_path import planning


def _payload(report):
    return {
        "version": VERSION,
        "prepared_at": datetime.now(UTC).isoformat(),
        "scope": "source-current bounded observation; a later proof run may differ",
        "limits": {"games": 10, "reader_seconds": READ_SECONDS, "output_bytes": 131072},
        "profile": report,
    }


def prepare(root, learner, *, database=None):
    deadline = time.monotonic() + PREPARE_SECONDS
    budget = Budget(deadline)
    directory, _ = planning(root, learner)
    with private_database(root, learner, database=database) as db:
        binding, report, _, _, _ = capture(db, learner, budget, prepare=True)
        key = binding_key(binding, learner)
        value = _payload(report)
        check_size(value)
        check_size({"binding": key, "payload": value, "sha256": digest(canonical(value))})

        def confirm():
            current, _, _, _, _ = capture(db, learner, budget)
            if current != binding:
                raise Unavailable("source changed")

        publish(directory, key, value, confirm, prefix=PREFIX)
        return value
