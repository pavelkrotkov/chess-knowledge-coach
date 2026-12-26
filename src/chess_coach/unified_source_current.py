"""Reject changed or revoked own-game evidence for existing sessions."""

import hashlib
import json

from .objective_fork_defense_budget import BudgetExceeded
from .objective_fork_defense_contract import is_source as defense
from .objective_pin_prevent_budget import BudgetExceeded as PinBudgetExceeded
from .objective_promotion_contract import OBJECTIVES as PROMOTION_OBJECTIVES
from .public_training_source import mate as public_mate
from .unified_corpus_mate_current import require_current as require_corpus_mate
from .unified_corpus_rehearsal import direct_corpus
from .unified_sources import resolve_source


def snapshot_hash(snapshot):
    encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def require_current(db, row, *, related_cache=None, related_check=None, _defense_hashes=None):
    require_corpus_mate(db, row, snapshot_hash)
    _require_related_current(db, row, related_cache, related_check)
    from .related_transfer_current import require_current as require_transfers_current

    require_transfers_current(
        db, row, snapshot_hash, fork_check=related_check, fork_cache=related_cache
    )
    if not _needs_current(row):
        return
    try:
        digest = _current_hash(db, row, _defense_hashes)
        if digest is None or digest != row["snapshot_hash"]:
            raise ValueError
    except (BudgetExceeded, PinBudgetExceeded):
        raise
    except ValueError:
        raise ValueError("practice source unavailable or stale") from None


def _current_hash(db, row, hashes):
    # A listing owns this dictionary for one read snapshot. Each attempt
    # still checks its own transfer bindings above and its saved hash.
    if hashes is None or not defense(row):
        return snapshot_hash(_snapshot(db, row))
    key = tuple(
        row[k] for k in ("subject", "source_type", "source_version", "objective", "source_key")
    )
    if key not in hashes:
        try:
            hashes[key] = snapshot_hash(_snapshot(db, row))
        except (BudgetExceeded, PinBudgetExceeded):
            raise
        except ValueError:
            # A missing or retired source also applies to every copy.
            hashes[key] = None
    return hashes[key]


def _needs_current(row):
    return (
        row["source_type"] == "own-game"
        or (
            row["source_type"] == "public"
            and (row["objective"] in PROMOTION_OBJECTIVES or public_mate(row))
        )
        or direct_corpus(row)
    )


def _snapshot(db, row):
    from .fork_repeat_source import shared_snapshot

    return shared_snapshot(db, row, _resolve_snapshot)


def _resolve_snapshot(db, row):
    if public_mate(row):
        # The immutable exact snapshot was proved at admission; GET only rebinds it.
        from .unified_sources import _public

        return _public(db, row["source_version"], row["source_key"], verify=False)
    return resolve_source(
        db, row["source_type"], row["source_version"], row["source_key"], subject=row["subject"]
    )


def _related_source(db, row, binding, cache, check):
    from .related_capture_source import source_for_position

    key = (row["subject"], binding["position_id"])
    if cache is not None and key in cache:
        return cache[key]
    source = (
        source_for_position(db, *key, check=check)
        if check is not None
        else source_for_position(db, *key)
    )
    if cache is not None:
        cache[key] = source
    return source


def _require_related_current(db, row, cache=None, check=None):
    binding = json.loads(row["provenance_json"]).get("related_capture")
    if binding is None:
        return
    try:
        source = _related_source(db, row, binding, cache, check)
        if snapshot_hash(source) != binding["source_snapshot_hash"]:
            raise ValueError
        # A corpus assessment additionally binds its reset setup and certificate.
        if binding.get("assessment"):
            from .related_capture_objective import current

            current(db, row, binding, snapshot_hash)
    except (ValueError, TypeError, KeyError):
        raise ValueError("practice source unavailable or stale") from None
