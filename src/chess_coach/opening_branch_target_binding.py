"""Bind and recheck a public session against every owned occurrence."""

from .opening_integrated_public_files import finish
from .opening_integrated_public_session import Session


def identity(scope, session, branch):
    if branch not in {"played", "candidate"}:
        raise ValueError("public branch unavailable")
    identity = session.identity
    match = next(
        (item for item in scope.occurrences if item.position_id == session.position_id), None
    )
    if match is None:
        raise ValueError("public and owned branch differ")
    actual = (
        session.game_id,
        identity["ply"],
        identity["color"],
        identity["source"]["parent"],
        identity["source"]["played"],
    )
    expected = (match.game_id, match.ply, scope.color, scope.parent, match.move)
    if actual != expected:
        raise ValueError("public and owned branch differ")
    if scope.kind == "exact_branch_occurrences" and (match.move, session.position_id) != (
        scope.move,
        scope.exemplar_position,
    ):
        raise ValueError("public and owned branch differ")
    return identity


def confirm(db, learner, scope, session, branch, budget):
    budget.check()
    identity(scope, session, branch)
    session.confirm()
    finish(session)
    budget.check()


def admit(db, learner, scope, session, branch, budget):
    if not isinstance(session, Session) or session.db is not db or session.subject != learner:
        raise ValueError("public session unavailable")
    if session.deadline > budget.expires:
        raise ValueError("public deadline exceeds request")
    return identity(scope, session, branch)
