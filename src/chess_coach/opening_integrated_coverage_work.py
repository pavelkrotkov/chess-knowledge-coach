"""Preserve the actual work units for bounded family-specific counters."""


def special(units, result, kind):
    for name in ("exchange_nodes", "nodes_used"):
        if name in result:
            units[name] = "search nodes"
    for name in ("branch_proofs", "created_pin_proofs"):
        if name in result:
            units[name] = "proof evaluations"
    for name in ("native_attempted", "native_completed", "native_qualified"):
        if name in result:
            units[name] = "native searches"
    _family(units, result, kind)


def _family(units, result, kind):
    if kind in {"skewer_prevention", "discovery_material_prevention", "discovery_mate_prevention"}:
        for name in ("checked", "finished", "unvisited"):
            if name in result:
                units[name] = "source positions"
    if kind == "fork":
        units.update(
            {
                name: "candidate roots"
                for name in ("roots", "geometries", "material", "mate")
                if name in result
            }
        )
    if kind == "king_shelter":
        units.update(
            {
                "checked": "two-pass position visits",
                "unvisited": "two-pass position visits",
                "calls": "proof calls",
                "probes": "geometry probes",
                "unfinished": "games",
            }
        )
