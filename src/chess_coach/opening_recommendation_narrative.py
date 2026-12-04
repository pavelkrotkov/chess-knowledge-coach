"""Describe selected, compared and reference evidence without global claims."""


def _worked(targets, branch):
    lines = []
    for target in targets:
        material = target.get("material")
        if material:
            named = ", ".join(str(item) for item in material.get("targets", [])) or "unknown"
            continuation = material.get("continuation", "unavailable")
            lines.append(
                f"Public example after the {branch}: {target['skill']} {target['operation']} "
                f"({target['status']}); {material['move']}, named targets {named}, "
                f"reply {material['reply']}, continuation {continuation}; {material['consequence']}. "
                f"Source: {material['source']}; license: {material['license']} ({material['license_url']})."
            )
    return lines


def _preparation(row):
    history = row["preparation"].get("history", {})
    result = [
        f"Preparation status {history.get('status', 'unknown')}; "
        f"checked games {history.get('checked_games', 'unknown')}; "
        f"skipped games {history.get('skipped_games', 'unknown')}."
    ]
    for name in ("played", "alternative"):
        branch = history.get("branches", {}).get(name, {})
        unseen = branch.get("not_seen_edges")
        result.append(
            f"{name.title()} prefix: {branch.get('plies', 'unknown')} plies, "
            f"{branch.get('covered_edges', 'unknown')} covered edges, "
            f"{unseen if unseen is not None else 'unknown'} unseen edges in this sample."
        )
    return " ".join(result)


def _ranking(label, value):
    winner = value["winner"] if value["winner"] is not None else "no qualified winner"
    return (
        f"{label}: eligible {value['eligible']}, winner {winner}, "
        f"tie {value['tie']}, provisional {value['provisional']}, scope {value['scope']}."
    )


def note(value):
    judgments = value["judgments"]
    lines = [f"Selected by the learner: {value['selected']}."]
    for row in judgments["alternatives"]:
        admission = row["admission"]
        fit = row["fit"]
        development = row["development"]
        lines.append(
            f"{row['choice']['san']}: admission {admission['status']} "
            f"({admission.get('reason', 'checked')}); fit {fit['status']} "
            f"({fit.get('basis', 'unknown')}); developmental evidence {development['status']} "
            f"({development.get('reason', development.get('comparative_value', 'unknown'))})."
        )
        lines.append(_preparation(row))
        label = (
            "selected alternative"
            if row["choice"]["uci"] == value["selected"]
            else "compared alternative"
        )
        lines.extend(_worked(development["targets"], label))
    lines.extend(_worked(judgments["reference_targets"], "recorded branch"))
    lines.extend(
        (_ranking("Fit", judgments["fit"]), _ranking("Development", judgments["development"]))
    )
    lines.append(
        "Reference opportunities are not alternative experiments. Missing evidence remains unknown; "
        "observations do not establish opening causation, preference or mastery."
    )
    return " ".join(lines)
