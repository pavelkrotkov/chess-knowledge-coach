"""Legal move rendering, immediate mates, and a shared node budget."""

from dataclasses import dataclass


@dataclass
class Budget:
    limit: int = 6000
    nodes: int = 0

    @classmethod
    def fresh(cls, limit, existing=None):
        if existing is None:
            return cls(limit)
        if not isinstance(existing, cls) or existing.limit != limit or existing.nodes:
            raise ValueError("invalid proof budget")
        return existing

    def visit(self):
        if self.nodes >= self.limit:
            return False
        self.nodes += 1
        return True


def move_view(board, move):
    return {"uci": move.uci(), "san": board.san(move)}


def immediate_mates(board, *, check=None):
    mates = []
    tick = check or (lambda: None)
    for move in sorted(board.legal_moves, key=lambda item: item.uci()):
        tick()
        view = move_view(board, move)
        board.push(move)
        try:
            if board.is_checkmate():
                mates.append(view)
        finally:
            board.pop()
    tick()
    return mates
