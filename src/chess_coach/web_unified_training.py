"""Read the optional scheduled-item identity for unified practice."""

from flask import current_app, request
from itsdangerous import BadSignature, Signer

from .objective_fork_contract import MISS_VERSION


def _signer():
    # A competing Library start can still refer to the same source after a
    # CLI enrollment. Plan windows retain their separate revision and expiry.
    return Signer(current_app.config["SECRET_KEY"], salt="scheduled-fork-snapshot")


def signed_fork_snapshot(value):
    return _signer().sign(value).decode("ascii")


def snapshot():
    value = request.form.get("snapshot")
    scheduled = request.form.get("training") == "1" or "item_id" in request.form
    if not scheduled or request.form.get("version") != MISS_VERSION:
        return value
    if not value or len(request.form.getlist("snapshot")) != 1:
        raise ValueError("Refresh the scheduled fork before starting.")
    try:
        # Pass the original digest through to the transaction's current-source check.
        digest = _signer().unsign(value).decode("ascii")
        if value != signed_fork_snapshot(digest):
            raise ValueError("Invalid scheduled fork snapshot.")
        return digest
    except BadSignature:
        raise ValueError("Refresh the scheduled fork before starting.") from None


def item_id():
    value = request.form.get("item_id")
    if value is None:
        return None
    if not value.isascii() or not value.isdigit() or not 0 < int(value) < 2**63:
        raise ValueError("invalid training item")
    return int(value)
