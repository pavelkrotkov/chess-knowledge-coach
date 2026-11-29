"""Verify both archived streams against the pinned raw source."""

import os

from .native_upgrade_integrity import verify as verify_integrity
from .native_upgrade_pair_paths import _identity, _stable
from .native_upgrade_pair_paths import prepare as prepare_paths
from .recovery_deadline import Deadline
from .recovery_pair_stream import compare
from .recovery_paths import ensure_no_companions

PAIR_SECONDS = 3600


def prepare(root, source, pair, archive, restored, codec):
    if not any(value is not None for value in pair):
        return Deadline(), None
    if (
        not all(value is not None for value in pair)
        or archive is not None
        or restored is not None
        or codec != "gzip"
    ):
        raise ValueError("invalid physical pair inputs")
    deadline = Deadline(PAIR_SECONDS)
    return deadline, prepare_paths(root, source, *pair, deadline)


def verify(connection, raw, prepared, deadline):
    paths, identities, value = prepared
    _stable(paths, identities)
    if _identity(os.fstat(raw.fileno())) != identities[0]:
        raise ValueError("pinned source changed")
    if identities[0][4] != value["raw_bytes"]:
        raise ValueError("pair source length differs")
    verify_integrity(connection)
    for path, archive in zip(paths[1:3], value["archives"], strict=True):
        compare(
            path, archive, raw, value["raw_bytes"], value["raw_sha256"], deadline, deadline.check
        )
    _stable(paths, identities)
    ensure_no_companions(paths[0])
    deadline.check()
