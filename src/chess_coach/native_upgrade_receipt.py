"""Bind root-attested restore evidence to project files and the current source."""

import json

from .native_upgrade_pair_paths import _file, _identity
from .native_upgrade_receipt_record import validate
from .recovery_pair_stream import raw_digest

LIMIT = 1024 * 1024


def _digest(path, deadline):
    with path.open("rb") as stream:
        return raw_digest(stream, deadline, deadline.check)


def _entry(root, entry, source, deadline):
    path, info = _file(root, entry["path"])
    source_info = source.stat()
    if info[:2] == (source_info.st_dev, source_info.st_ino):
        raise ValueError("restore evidence aliases source")
    if _digest(path, deadline) != entry["sha256"] or _identity(path.stat()) != info:
        raise ValueError("restore evidence changed")
    return path


def verify(root, source, metadata, receipt, expected_sha, consent_sha, deadline):
    """Validate attestation; the caller separately compares both current archives."""
    path, info = _file(root, receipt)
    if info[4] > LIMIT:
        raise ValueError("restore receipt unavailable")
    entry = {"path": str(path), "sha256": expected_sha}
    _entry(root, entry, source, deadline)
    value = json.loads(path.read_text(encoding="utf-8"))
    if _identity(path.stat()) != info:
        raise ValueError("restore receipt changed")
    validate(value, source, consent_sha)
    if _entry(root, value["pair_metadata"], source, deadline) != metadata:
        raise ValueError("restore metadata differs")
    _entry(root, value["log"], source, deadline)
