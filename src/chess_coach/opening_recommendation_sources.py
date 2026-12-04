"""Describe only source-bound evidence included in a revision rationale."""


def provenance(label, source):
    return "{}: {}; license: {} ({}); preparation version: {}.".format(
        label,
        source["example"]["source"],
        source["reference"]["license"],
        source["reference"]["license_url"],
        source["version"],
    )


def details(nomination, judgments, item):
    source = nomination.get("source")
    details = "Nominal control: {}. ".format(
        nomination.get("nominal_control", judgments.get("nominal_control", "unknown"))
    )
    if source:
        details += provenance("Public example after the recorded branch", source)
    for target in judgments.get("reference_targets", []):
        material = target.get("material")
        if material and material["kind"] != "fork":
            details += " Worked {}: {}; reply {}; {}. Source: {}. ".format(
                target["skill"],
                material["move"],
                material["reply"],
                material["consequence"],
                material["source"],
            )
    selected_source = item.get("development", {}).get("source")
    if selected_source:
        details += " " + provenance(
            "Public example after the selected alternative", selected_source
        )
    return details
