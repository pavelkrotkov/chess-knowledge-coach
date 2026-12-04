"""Recheck a subject's fixed style inputs without computing any chess proof."""

from .deep_selection_source import learner_key
from .style_projection_analysis import analysis
from .style_projection_cohort import cohort
from .style_projection_digest import SourceDigest
from .style_projection_environment import environment
from .style_projection_evidence import evidence
from .style_projection_opening import opening
from .style_projection_schedule import schedule

VERSION = "owned-style-projection-input-v1"


def _schema(source):
    for name in ("main", "temp"):
        source.query(
            "schema:" + name,
            f"""SELECT type,name,tbl_name,sql FROM {name}.sqlite_master
            WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name LIMIT 50001""",
        )
    source.query("user-version", "PRAGMA user_version")
    source.query("schema-version", "PRAGMA schema_version")
    for table in ("analysis_provenance_settings", "detector_input_settings", "digest_settings"):
        source.query("setting:" + table, f"SELECT id,compact FROM {table} ORDER BY id LIMIT 2")


def fingerprint(connection, learner, budget):
    source = SourceDigest(connection)
    key = learner_key(learner)
    source.part("contract", (VERSION, key))
    _schema(source)
    games = cohort(source, learner)
    positions, engines = schedule(source, key, games)
    positions, _ = analysis(source, games, key, positions)
    evidence(source, learner, positions)
    graphs = opening(source, games)
    data = source.value()
    external = SourceDigest(connection)
    environment(external, engines, budget.check)
    return data, external.value(), engines, graphs


def external(connection, engines, budget, *, watch=None):
    source = SourceDigest(connection)
    if watch is None:
        environment(source, engines, budget.check)
    else:
        environment(source, engines, budget.check, watch=watch)
    return source.value()
