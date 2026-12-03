"""Keep compact examples in each original branch and independent origin."""

from .opening_integrated_coverage import branch
from .opening_integrated_example import examples, observations
from .opening_integrated_forcing import contexts


def _origins(value, result):
    origins = value.get("origins")
    if not isinstance(origins, dict):
        return
    for origin, item in origins.items():
        if isinstance(item, dict) and origin in result.get("origins", {}):
            result["origins"][origin]["examples"] = examples(item)


def branch_row(value, kind, label):
    if kind == "fork":
        value = value.get("forks") if isinstance(value, dict) else None
    result = branch(value, kind)
    result["examples"] = examples(value)
    if kind in {"capture_pv", "defense_pv"}:
        result["observations"] = observations(value)
    if isinstance(value, dict):
        _origins(value, result)
        if kind == "forcing_response":
            result.update(contexts(value))
    result["detail"] = {"proof_kind": "fork" if kind == "capture" else kind, "branch": label}
    return result
