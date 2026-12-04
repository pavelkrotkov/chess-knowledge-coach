"""Find legal captures of the pinner with bounded material verification."""

from .material_lines import material
from .pin_capture import capture


def capture_defenses(board, candidates, *, check=None):
    initial = material(board, board.turn)
    attackers = {attacker for attacker, _ in candidates}
    options = {"check": check} if check is not None else {}
    result = []
    for move in board.legal_moves:
        if check is not None:
            check()
        if move.to_square in attackers and capture(
            board, move.from_square, move.to_square, board.turn, initial, **options
        ):
            result.append({"move": move.uci(), "san": board.san(move)})
    if check is not None:
        check()
    return result
