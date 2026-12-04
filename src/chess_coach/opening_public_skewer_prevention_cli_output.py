"""Render new-family CLI output inside the current read transaction."""

from . import opening_public_skewer_prevention_output as bounds


def render(value, deadline, connection, version):
    text = bounds.encode(value, "skewer_prevention")
    if connection.execute("PRAGMA data_version").fetchone()[0] != version:
        raise ValueError("opening decision changed")
    if bounds.time.monotonic() >= deadline:
        raise TimeoutError("opening profile deadline")
    return text


def read(report, arguments, args):
    options = (
        {"render": render}
        if args.proof_kind
        in {
            "skewer_prevention",
            "discovery_material_prevention",
            "discovery_mate_prevention",
            "king_shelter",
        }
        else {}
    )
    value = report(
        *arguments,
        args.reference,
        fork_window=args.fork_window,
        proof_kind=args.proof_kind,
        **options,
    )
    return value, bool(options)


def output(value, kind, rendered):
    return value if rendered else bounds.encode(value, kind)
