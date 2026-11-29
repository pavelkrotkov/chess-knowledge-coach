"""Coordinate admission and a single native migration under maintenance."""

from .native_upgrade_attempt import operate
from .native_upgrade_memory import ADDRESS_BYTES, HEAP_BYTES
from .native_upgrade_memory import configure as memory_limit
from .native_upgrade_pair import prepare
from .native_upgrade_source import path
from .native_upgrade_tool import identity


def execute(args):
    if not args.acknowledge_offline_maintenance:
        raise ValueError("offline maintenance acknowledgment required")
    memory_limit()
    deadline, prepared = prepare(
        args.project_root,
        args.source,
        (args.pair_a, args.pair_b, args.pair_metadata),
        None,
        None,
        "gzip",
    )
    source, root = path(args.source, args.project_root)
    if prepared is None or source != prepared[0][0]:
        raise ValueError("current recovery pair required")
    tool = identity(root, args.tool_commit, deadline)
    result = operate(args, source, root, prepared, deadline)
    return {
        **result,
        "application_commit": args.application_commit,
        "tool_commit": args.tool_commit,
        "tool_source_sha256": tool,
        "process_address_limit_bytes": ADDRESS_BYTES,
        "sqlite_hard_heap_limit_bytes": HEAP_BYTES,
    }
