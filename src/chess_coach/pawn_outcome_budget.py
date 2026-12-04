"""Shared live-node account for bounded pawn outcome and promotion proofs."""

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class Budget:
    limit: int
    nodes: int = 0
    native_wdl: dict[str, int] = field(default_factory=dict)
    check: Callable[[], None] | None = None

    def visit(self):
        if self.check is not None:
            self.check()
        if self.nodes >= self.limit:
            return False
        self.nodes += 1
        return True
