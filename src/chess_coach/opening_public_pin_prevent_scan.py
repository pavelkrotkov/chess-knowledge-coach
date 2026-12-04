"""Inspect bounded source positions without treating unvisited roots as negative."""

from .opening_public_mate_coverage import observation
from .opening_public_pin_prevent_created import inspect as created
from .opening_public_pin_prevent_example import example
from .opening_public_pin_prevent_existing import inspect as existing
from .opening_public_prevention_observe import ProofLimit


def _expired(check):
    try:
        check()
    except TimeoutError:
        return True
    return False


def scan(
    attribution, source, moves, rows, candidates, censored, origin, start, deadline, check, charge
):
    incomplete = False
    inspected = roots = 0
    observer = {"existing": existing, "created": created}[origin]
    for number, (ply, board, recorded) in enumerate(candidates):
        try:
            check()
            proof, checked, partial = observer(
                board.copy(stack=True), recorded, start, deadline, check, charge
            )
        except (TimeoutError, ProofLimit) as error:
            result = observation(censored, analyzed=bool(inspected), incomplete=True)
            return {
                **result,
                "interrupted": True,
                "proof_limit": isinstance(error, ProofLimit),
                "positions_inspected": inspected,
                "roots_nominated": roots,
                "positions_unvisited": len(candidates) - number,
            }
        inspected += 1
        roots += checked
        incomplete |= partial
        if proof is not None:
            value = example(attribution, source, moves, rows, ply, board, recorded, proof)
            interrupted = _expired(check)
            incomplete |= interrupted
            result = observation(censored, example=value, analyzed=True, incomplete=incomplete)
            return {
                **result,
                "interrupted": interrupted,
                "positions_inspected": inspected,
                "roots_nominated": roots,
                "positions_unvisited": len(candidates) - number - 1,
            }
    interrupted = _expired(check)
    incomplete |= interrupted
    result = observation(censored, analyzed=bool(inspected), incomplete=incomplete)
    return {
        **result,
        "interrupted": interrupted,
        "positions_inspected": inspected,
        "roots_nominated": roots,
        "positions_unvisited": 0,
    }
