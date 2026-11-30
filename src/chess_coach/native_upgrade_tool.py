"""Bind the executing maintenance modules to their reviewed tool release."""

import hashlib
from pathlib import Path

from .native_upgrade_binding import _release

MODULES = (
    "native_upgrade_admission",
    "native_upgrade_admit",
    "native_upgrade_binding",
    "native_upgrade_capacity",
    "native_upgrade_extents",
    "native_upgrade_filesystem",
    "native_upgrade_layout",
    "native_upgrade_receipt",
    "native_upgrade_receipt_record",
    "native_upgrade_witness",
    "native_upgrade_writer",
    "native_upgrade_rollback",
    "native_upgrade_attempt",
    "native_upgrade_outcome",
    "native_upgrade_execute",
    "native_upgrade_operator",
    "native_upgrade_tool",
    "recovery_capacity",
)


def identity(root, commit, deadline):
    release = _release(root, commit) / "source" / "src" / "chess_coach"
    running = Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for name in MODULES:
        deadline.check()
        old, new = release / f"{name}.py", running / f"{name}.py"
        if old.is_symlink() or new.is_symlink() or old.read_bytes() != new.read_bytes():
            raise ValueError("maintenance tool identity changed")
        digest.update(name.encode() + b"\0" + hashlib.sha256(old.read_bytes()).digest())
    return digest.hexdigest()
