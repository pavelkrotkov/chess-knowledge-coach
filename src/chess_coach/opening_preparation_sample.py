"""Project checked sample sets onto both bounded opening prefixes."""


def project(graph, sample, limits, time_projection):
    positions, edges, checked, skipped, flags, binding = sample
    wanted_positions = set(graph["played"]["positions"]) | set(graph["alternative"]["positions"])
    wanted_edges = set(graph["played"]["edges"]) | set(graph["alternative"]["edges"])
    incomplete = skipped > 0 or any(flags.values())
    covered_positions = len(wanted_positions & positions)
    covered_edges = len(wanted_edges & edges)
    return {
        "status": "incomplete" if incomplete else "checked",
        "checked_games": checked,
        "skipped_games": skipped,
        "covered_positions": covered_positions,
        "covered_edges": covered_edges,
        "not_seen_positions": None if incomplete else len(wanted_positions) - covered_positions,
        "not_seen_edges": None if incomplete else len(wanted_edges) - covered_edges,
        "time_projection": time_projection,
        "limits": limits,
        "uncertainty": flags,
        "sample_binding": binding,
        "branches": {
            name: _coverage_branch(graph[name], positions, edges, incomplete)
            for name in ("played", "alternative")
        },
    }


def _coverage_branch(branch, positions, edges, incomplete):
    wanted_positions = set(branch["positions"])
    wanted_edges = set(branch["edges"])
    seen_positions = len(wanted_positions & positions)
    seen_edges = len(wanted_edges & edges)
    return {
        "plies": branch["plies"],
        "unique_positions": len(wanted_positions),
        "unique_edges": len(wanted_edges),
        "covered_positions": seen_positions,
        "covered_edges": seen_edges,
        "not_seen_positions": None if incomplete else len(wanted_positions) - seen_positions,
        "not_seen_edges": None if incomplete else len(wanted_edges) - seen_edges,
    }
