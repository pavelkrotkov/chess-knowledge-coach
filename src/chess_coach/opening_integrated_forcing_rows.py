"""Keep actual per-objective status and reason in a forcing-response row."""


def _status(value):
    if not isinstance(value, dict):
        return {"status": "unknown"}
    return {name: value.get(name) for name in ("status", "reason")}


def row(value):
    return {
        "uci": value.get("uci"),
        "san": value.get("san"),
        "mate": _status(value.get("mate")),
        "protection": _status(value.get("protection")),
        "guard": _status(value.get("guard")),
    }
