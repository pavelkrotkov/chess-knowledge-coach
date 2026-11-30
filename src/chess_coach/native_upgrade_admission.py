"""Evaluate conditional native-upgrade space on an already-pinned connection."""

import os
import resource

from .native_upgrade_available_memory import available
from .native_upgrade_binding import application
from .native_upgrade_capacity import admission as capacity
from .native_upgrade_extents import initialized
from .native_upgrade_filesystem import ext4
from .native_upgrade_memory import ADDRESS_BYTES, HEAP_BYTES, HOST_RESERVE
from .native_upgrade_pair import verify as verify_pair
from .native_upgrade_plan import _inspect
from .native_upgrade_receipt import verify as verify_receipt
from .native_upgrade_source import unchanged
from .native_upgrade_witness import check as check_witness


def _memory(connection):
    if available() < ADDRESS_BYTES + HOST_RESERVE:
        raise ValueError("memory headroom unavailable")
    if resource.getrlimit(resource.RLIMIT_AS)[0] != ADDRESS_BYTES:
        raise ValueError("address limit unavailable")
    if connection.execute("PRAGMA hard_heap_limit").fetchone()[0] != HEAP_BYTES:
        raise ValueError("SQLite heap limit unavailable")
    if connection.execute("PRAGMA temp_store").fetchone()[0] != 2:
        raise ValueError("memory-only temporary storage unavailable")


def inspect(connection, raw, source, root, prepared, args, deadline):
    """Evaluate without ending the source pin or modifying the source."""
    if not connection.in_transaction:
        raise ValueError("pinned source transaction required")
    _memory(connection)
    before = source.stat()
    ext4(root, source)
    closure = application(root, args.application_commit, deadline)
    check_witness(root, source, args.allocation_witness, args.witness_fsynced, deadline)
    verify_receipt(
        root,
        source,
        prepared[0][3],
        args.restore_receipt,
        args.receipt_sha256,
        args.consent_sha256,
        deadline,
    )
    raw.seek(0)
    layout = _inspect(connection, source, raw, root, deadline)
    if raw.seek(0, os.SEEK_HOLE) != before.st_size:
        raise ValueError("source contains a hole")
    initialized(raw, before.st_size, deadline)
    verify_pair(connection, raw, prepared, deadline)
    result = capacity(
        root, source, layout["page_count"], layout["journal_existing_pages_bound"], deadline
    )
    unchanged(source, before)
    return {
        **result,
        "metadata_sector_pages": layout["metadata_sector_pages"],
        "freelist_pages": layout["freelist_pages"],
        "journal_existing_pages_bound": layout["journal_existing_pages_bound"],
        "status": "conditional",
        "application_commit": args.application_commit,
        "migration_closure_sha256": closure,
        "physical_pair_current": True,
        "full_restore_attested": True,
        "activation_allowed": False,
        "scope": "Conditional ceiling only; actual writer settings, maintenance and success remain required.",
    }
