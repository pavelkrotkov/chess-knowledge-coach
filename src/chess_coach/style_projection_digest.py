"""Stream fixed private source rows into a deterministic, non-reversible binding."""

import hashlib
import json
import math

from .style_projection_budget import Unavailable


def _value(value):
    if isinstance(value, bytes):
        return {"blob": value.hex()}
    if isinstance(value, float) and not math.isfinite(value):
        raise Unavailable("non-finite source value")
    return value


class SourceDigest:
    def __init__(self, connection):
        self.connection = connection
        self.digest = hashlib.sha256(b"owned-style-projection-input-v1\n")

    def part(self, label, values):
        encoded = json.dumps(
            [label, [_value(value) for value in values]],
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
        self.digest.update(len(encoded).to_bytes(8, "big"))
        self.digest.update(encoded)

    def query(self, label, statement, parameters=()):
        self.part("query", (label, *parameters))
        result = []
        for row in self.connection.execute(statement, parameters):
            values = tuple(row)
            self.part("row", values)
            result.append(values)
        self.part("end", (len(result),))
        return result

    def value(self):
        return self.digest.hexdigest()
