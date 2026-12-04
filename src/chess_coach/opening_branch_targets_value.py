"""Build the compact source-bound target result before final checks."""

from .fact_fingerprint import canonical, digest


def value(scope, session, branch, identity, owned, public, selection):
    result = {
        "version": "opening-branch-targets-v1",
        "status": "incomplete" if owned["incomplete"] else "checked",
        "scope": scope.kind,
        "side": scope.color,
        "branch": scope.move if scope.kind == "exact_branch_occurrences" else None,
        "selected_games": len(scope.occurrences),
        "scope_binding": {
            "database_sha256": digest(canonical(identity["database"])),
            "subject_key": identity["source"]["learner_key"],
            "selected_history_sha256": identity["source"]["history_fingerprint"],
            "graph_sha256": identity["source"]["graph_sha256"],
            "graph_version": identity["source"]["graph_version"],
            "classifier_version": identity["source"]["classifier_version"],
            "parent_sha256": digest(canonical(scope.parent)),
            "selection_coverage_sha256": selection.coverage_sha256 if selection else None,
            "selection_partial": selection.partial if selection else None,
            "path": list(scope.path),
            "exemplar_position": scope.exemplar_position,
            "occurrences": [
                {
                    "game_id": item.game_id,
                    "position_id": item.position_id,
                    "game_key": item.game_key,
                    "ply": item.ply,
                    "move": item.move,
                    "played_at": item.played_at,
                    "history_sha256": item.history_sha256,
                }
                for item in scope.occurrences
            ],
        },
        "nominal_control": identity["control"],
        "owned": owned,
        "public": public,
        "source": {
            "reference": identity["reference"],
            "index_sha256": identity["index_sha256"],
            "transform": identity["transform"],
            "alternative": session.alternative,
            "game_id": session.game_id,
            "position_id": session.position_id,
            "ply": identity["ply"],
            "demand_branch": branch,
        },
    }
    result["fingerprint"] = digest(canonical(result))

    return result
