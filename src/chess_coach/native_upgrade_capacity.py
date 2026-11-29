"""Calculate a conditional physical ceiling for one native upgrade."""

import os

from .recovery_capacity import MIN_WORKING, PROJECT_LIMIT, RESERVE, allocated

PAGE = 4096


def admission(root, source, pages, affected, deadline):
    """Budget the journal and worst-case main-file growth before choosing a page cap."""
    logical_journal = 4104 * affected + 65536
    journal_blocks = (logical_journal + PAGE - 1) // PAGE
    journal_bytes = PAGE * (6 * journal_blocks + 6)
    used = allocated(root, deadline)
    filesystem = os.statvfs(source.parent)
    free = filesystem.f_bavail * filesystem.f_frsize
    available = min(PROJECT_LIMIT - used, free) - RESERVE - MIN_WORKING - journal_bytes
    growth = max(0, (available // PAGE - 6) // 19)
    if available < 6 * PAGE:
        raise ValueError("conditional migration space unavailable")
    return {
        "page_count": pages,
        "max_page_count": pages + growth,
        "journal_logical_bytes": logical_journal,
        "journal_allocated_bound_bytes": journal_bytes,
        "main_growth_allocated_bound_bytes": PAGE * (19 * growth + 6),
        "project_allocated_bytes": used,
        "filesystem_available_bytes": free,
        "working_bytes": MIN_WORKING,
        "reserve_bytes": RESERVE,
    }
