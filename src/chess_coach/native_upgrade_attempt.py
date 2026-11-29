"""Run one admitted writer attempt and classify its outcome."""

import sqlite3
from contextlib import closing

from .native_upgrade_admission import _memory, inspect
from .native_upgrade_outcome import failure, rollback, success
from .native_upgrade_rollback import failed
from .native_upgrade_writer import begin, configure, limit, migrate


def _operate(args, source, root, prepared, deadline, started):
    failure_result = None
    with source.open("rb") as raw, closing(sqlite3.connect(source, timeout=5)) as writer:
        configure(writer, deadline)
        report = inspect(writer, raw, source, root, prepared, args, deadline)
        _memory(writer)
        ceiling = limit(report, args.max_page_count)
        begin(writer, ceiling, deadline)
        started[0] = True
        try:
            migrate(writer)
        except BaseException as error:
            kind = failure(error)
            failure_result = (error, rollback(writer) if kind is not None else False)
        else:
            try:
                success(writer, deadline)
            except (sqlite3.Error, OSError, ValueError, TimeoutError, MemoryError):
                return {"status": "indeterminate", "activation_allowed": False}
    if failure_result is not None:
        return failed(root, source, prepared, deadline, *failure_result)
    report.pop("physical_pair_current")
    return {
        **report,
        "status": "verified",
        "max_page_count": ceiling,
        "physical_pair_matched_at_admission": True,
        "activation_allowed": False,
        "scope": "Schema upgrade verified; fallback and live acceptance remain required.",
    }


def operate(args, source, root, prepared, deadline):
    started = [False]
    try:
        return _operate(args, source, root, prepared, deadline, started)
    except (sqlite3.Error, OSError, MemoryError, KeyboardInterrupt):
        if started[0]:
            return {"status": "indeterminate", "activation_allowed": False}
        raise
