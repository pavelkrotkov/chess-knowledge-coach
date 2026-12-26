"""Rebind historical snapshots once per source within one lookup allowance."""

import json

from . import unified_training_versions
from .learner_identity import normalize_identity
from .objective_promotion_contract import OBJECTIVES
from .plan_promotion_catalog import collection
from .public_training_source import resolve
from .unified_corpus_mate import is_source
from .unified_corpus_mate_current import require_current
from .unified_source_current import snapshot_hash
from .unified_training_dispatch import policy
from .unified_training_item import SOURCE, source_ref

LABELS = {
    "mate_in_one": "Mate in one",
    "hanging_piece": "Capture",
    "fork": "Fork",
    "promotion": "Promotion",
}


class Lookups:
    def __init__(self, db, check):
        self.db = db
        self.check = check
        self.remaining = 100
        self.limited = False
        self.items = {}
        self.certificates = []
        self.catalog = None

    # Reserve every key before issuing SQL, including misses and joined keys.
    # A failed proof spends its allowance just like a successful one.
    def charge(self, count):
        self.check()
        if count > self.remaining:
            self.limited = True
            raise ValueError("lookup limit reached")
        self.remaining -= count

    def item(self, row, ref):
        key = row["item_id"]
        if key not in self.items:
            self.charge(1)
            item = self.db.connection.execute(
                """SELECT source_type,source_ref,skill,operation,scheduler_version,
                scheduler_config_json FROM training_items WHERE id=?""",
                (key,),
            ).fetchone()
            if item is None or item["source_ref"] != ref:
                raise ValueError("unlinked item")
            # Do not spend the budget retrying the same stale source.
            self.items[key] = None
            _current(self, row)
            self.items[key] = item
        if self.items[key] is None:
            raise ValueError("unavailable source")
        return self.items[key]


def _canonical(points):
    # The two canonical policies also pin the eight-task catalog. Share one
    # validation across the page. Reserve four collection probes plus up to
    # nine task rows for each of the three bounded queries, even on failure.
    if points.catalog is None:
        points.charge(31)
        points.catalog = False
        collection(points.db)
        points.catalog = True
    if not points.catalog:
        raise ValueError("unavailable promotion catalog")


def _current(points, row):
    if row["source_type"] == "corpus":
        # Resolve and certify each seek the ready corpus and the exact puzzle.
        points.charge(4)
        require_current(points.db, row, snapshot_hash)
    elif row["source_type"] == "public":
        if row["objective"] in OBJECTIVES:
            _canonical(points)
        # Collection and task, plus the optional standalone license lookup.
        points.charge(3)
        source = resolve(points.db, row["source_version"], row["source_key"], verify=False)
        if snapshot_hash(source) != row["snapshot_hash"]:
            raise ValueError("changed public task")
    else:
        from .scheduled_review_owned import current

        current(points, row)


def _identity(row):
    # Session creation serializes each line as an array of moves after
    # hashing the source. Restore its exact representation before comparing.
    snapshot = {
        "prompt_fen": row["prompt_fen"],
        "learner_color": row["learner_color"],
        "objective": row["objective"],
        "provenance": json.loads(row["provenance_json"]),
        "lines": [" ".join(line) for line in json.loads(row["lines_json"])],
    }
    if snapshot_hash(snapshot) != row["snapshot_hash"]:
        raise ValueError("invalid session snapshot")
    return source_ref(
        row["subject"], row["source_version"], row["source_key"], row["snapshot_hash"]
    )


def binding(points, row, subject):
    # Session ownership is exact. Enrollment and item references use the
    # normalized owner, so neither check can stand in for the other.
    owner = normalize_identity(subject)
    if not owner or (row["subject"], row["owner"]) != (subject, owner):
        raise ValueError("different learner")
    selected = policy(row)
    if selected:
        source, skill = selected.SOURCE, selected.SKILL
    elif is_source(row):
        selected = unified_training_versions
        source, skill = SOURCE, "mate_in_one"
    else:
        raise ValueError("unsupported practice")
    ref = _identity(row)
    item = points.item(row, ref)
    operation = getattr(selected, "OPERATION", "execute")
    if tuple(item)[:4] != (source, ref, skill, operation):
        raise ValueError("different training source")
    if (row["policy_version"], row["mapper_version"]) != (selected.POLICY, selected.MAPPER):
        raise ValueError("different learning policy")
    return item
