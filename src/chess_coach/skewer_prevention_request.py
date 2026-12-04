"""Validate the immutable request and its finite legal-history prefix."""

from .skewer_prevention_types import Request, Unavailable


def validate(request):
    if type(request) is not Request or type(request.prefix) is not tuple:
        raise ValueError("invalid request")
    if len(request.prefix) > 512:
        raise Unavailable("prefix limit")
    values = (
        request.setup_fen,
        request.current_fen,
        request.attacker,
        request.attacker_piece,
        request.king,
        request.rear,
        request.rear_piece,
        request.anchor,
        request.threat,
        request.defense,
        *request.prefix,
    )
    if any(type(value) is not str for value in values):
        raise ValueError("invalid request")
