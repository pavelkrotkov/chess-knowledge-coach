"""Revalidate the complete legacy public session source."""

from .fact_fingerprint import canonical, digest
from .opening_integrated_public_files import full
from .opening_public_proof_current import confirm as confirm_source
from .opening_public_proof_source import check


def confirm_session(session):
    for kind, window, previous in session.observed:
        if digest(canonical(session._read(kind, window))) != previous:
            raise ValueError("public preparation changed")
    confirm_source(
        session.db,
        session.root,
        session.subject,
        session.game_id,
        session.position_id,
        session.alternative,
        session.deadline,
        session.identity,
        session.index,
        session.full,
        session.version,
    )
    if session.full is None and full(session.root, session.subject, session.deadline) is not None:
        raise ValueError("full-history binding changed")
    check(session.deadline)
