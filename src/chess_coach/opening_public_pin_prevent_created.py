"""Bind created pin certificates to original-piece identities and a defense."""

from .fork_defense_safety import quiet_after
from .objective_pin_prevent_origin import _created
from .opening_public_pin_prevent_contract import qualify
from .opening_public_pin_prevent_roots import bounded, roots
from .pin_scan import scan


def inspect(board, recorded, start, deadline, check, charge):
    nominated, omitted = bounded(roots(board, recorded))
    incomplete = bool(omitted)
    for bad in nominated:
        check()
        after = quiet_after(board, bad)
        if after is None:
            incomplete = True
            continue
        found = scan(after, check=check, on_proof=charge)
        if found is None:
            incomplete = True
            continue
        incomplete |= bool(found["uncertain"])
        for threat in found["proven"]:
            for good in nominated:
                if good == bad:
                    continue
                check()
                named = _created(board, threat, bad, good)
                proof = qualify(board, named, bad, good, start, deadline, charge)
                if proof:
                    return proof, len(nominated), incomplete
                incomplete = True
    check()
    return None, len(nominated), incomplete
