"""Check imported decisions without changing their immutable source references."""

import json

from .curriculum_unified_identity import identity
from .fact_fingerprint import canonical, digest
from .fork_import_identity import read
from .objective_fork_contract import MISS_VERSION
from .objective_fork_source import resolve
from .unified_source_current import snapshot_hash
from .unified_training_owned_fork import SOURCE


def _position(db, owner, key):
    return db.connection.execute(
        """SELECT p.game_id,p.ply FROM evidence_mappings e
           JOIN positions p ON p.id=e.position_id WHERE e.id=? AND e.subject=?""",
        (key, owner),
    ).fetchone()


def _origin(db, game):
    try:
        return read(db, game)
    except (ValueError, TypeError):
        # Disputed or incomplete claims cannot identify another card.
        return None


def _same_decision(first, second, ply):
    if not first or not second:
        return False
    if not first.provider:
        return first.local_record is not None and first.local_record == second.local_record
    # A different reply or a longer score after the decision does not
    # change it. Require the same players, initial setup and path to the ply.
    return (
        first.provider == second.provider
        and first.replay[:2] == second.replay[:2]
        and first.replay[2][:ply] == second.replay[2][:ply]
    )


def _objective(db, owner, key, fingerprint, check):
    try:
        source = resolve(db, MISS_VERSION, key, owner, check=check)
    except ValueError:
        return None
    if snapshot_hash(source) != fingerprint:
        return None
    data = source["provenance"]
    return tuple(
        data[field]
        for field in (
            "objective_version",
            "history_mode",
            "fork_attacker",
            "fork_anchor",
            "gain_threshold",
        )
    )


def _peers(db, owner, key, ply, limit, check):
    # source_ref is canonical JSON. All keys for this owner and version
    # begin with the same two elements followed by a comma. Use the
    # existing (source_type, source_ref, skill, operation) index so other
    # learners cannot exhaust the scan. Still check each decoded binding.
    prefix = canonical([owner, MISS_VERSION])[:-1] + ","
    rows = db.connection.execute(
        """SELECT source_type,source_ref,skill,operation FROM training_items
           WHERE source_type=? AND source_ref>=? AND source_ref<?
           ORDER BY source_ref LIMIT ?""",
        (SOURCE, prefix, prefix + "\uffff", limit + 1),
    )
    subject = digest(owner)
    for index, row in enumerate(rows):
        check()
        if index == limit:
            raise ValueError("incomplete fork schedule")
        if (row["skill"], row["operation"]) != ("fork", "execute"):
            continue
        visible, ref = identity(row, subject)
        if not visible or ref[1] == key:
            continue
        position = _position(db, owner, ref[1])
        if position and position["ply"] == ply:
            yield position["game_id"], ref[1], ref[2]


def competing(db, reference, limit, check):
    owner, _, key, fingerprint = json.loads(reference)
    game, ply = _position(db, owner, key)
    first = None
    for peer, other, saved in _peers(db, owner, key, ply, limit, check):
        if first is None:
            first = _origin(db, game)
            if first is None:
                return False
        check()
        if _same_decision(first, _origin(db, peer), ply):
            # Only current snapshots compete. A revoked or superseded
            # source cannot stand in for the learner's current one.
            objective = _objective(db, owner, other, saved, check)
            if objective and objective == _objective(db, owner, key, fingerprint, check):
                return True
    return False
