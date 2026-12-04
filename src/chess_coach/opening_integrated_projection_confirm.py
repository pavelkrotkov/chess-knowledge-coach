"""Confirm the independent projection after the aggregate has been encoded."""

from .opening_public_proof_files import latest
from .style_projection_capture import _identity
from .style_projection_confirm import confirmed
from .style_projection_contract import PREFIX


def confirm(owner):
    if (
        confirmed(
            owner.db,
            owner.engines,
            owner.binding,
            owner.budget,
            owner.generation,
            owner.identity,
            True,
        )
        is not True
    ):
        raise ValueError("projection source changed")
    if latest(owner.directory, owner.key, prefix=PREFIX) != owner.value:
        raise ValueError("projection preparation changed")
    version = owner.budget.row(owner.db.connection.execute("PRAGMA data_version").fetchone())[0]
    if version != owner.generation or _identity(owner.db.path) != owner.identity:
        raise ValueError("projection database changed")
    owner.budget.check()
