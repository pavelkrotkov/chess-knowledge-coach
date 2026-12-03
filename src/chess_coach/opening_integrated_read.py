"""Build and finalize a bounded integrated profile under one deadline."""

from .opening_integrated_projection import projection
from .opening_integrated_public_files import finish
from .opening_integrated_public_session import Session
from .opening_integrated_value import assemble
from .opening_public_proof_source import check
from .style_projection_size import check as check_size


def _match(value, session, move):
    if value is None:
        return
    expected = session.identity
    if (
        value.get("reference") != "recent"
        or value.get("index_sha256") != expected["index_sha256"]
        or value.get("source_metadata") != expected["reference"]
        or value.get("decision_ply") != expected["ply"]
        or value.get("control") != expected["control"]
        or value.get("branch_move") != move
    ):
        raise ValueError("public branch source differs")


def read(
    db, opened, version, root, subject, decision, alternative, played, candidate, deadline, render
):
    session = Session(
        db,
        root,
        subject,
        decision["game_id"],
        decision["position_id"],
        alternative,
        deadline,
    )
    if session.identity["database"] != opened or session.version != version:
        raise ValueError("public database handle differs")
    _match(played, session, decision["played_uci"])
    _match(candidate, session, alternative)
    with projection(root, subject, db.path, deadline, opened) as owned:
        value = assemble(session, owned, decision, played, candidate)
        check_size(value)
        output = render(value)
        session.confirm()
        owned.confirm()
        finish(session)
        check(deadline)
        return output
