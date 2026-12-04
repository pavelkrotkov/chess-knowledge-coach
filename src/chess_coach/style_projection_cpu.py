"""Bind normalized engine CPU compatibility inputs."""

import platform
from pathlib import Path

from .style_projection_budget import Unavailable

CPUINFO_BYTES = 2 * 1024 * 1024


def value(check):
    path = Path("/proc/cpuinfo")
    try:
        with path.open("rb") as stream:
            raw = stream.read(CPUINFO_BYTES + 1)
    except OSError:
        raw = None
    check()
    if raw is not None and len(raw) > CPUINFO_BYTES:
        raise Unavailable("cpu information limit")
    flags = _flags(raw)
    machine = platform.machine().lower()
    return (
        machine,
        machine in {"x86_64", "amd64"},
        "popcnt" in flags if flags else None,
        bool(flags),
        " ".join(sorted(flags)),
    )


def cpu(source, check, *, watch=None):
    current = value(check)
    source.part("compatibility", current)
    if watch is not None:
        watch.cpu = current


def _flags(raw):
    flags = set()
    if raw is None:
        return flags
    for line in raw.decode("utf-8").splitlines():
        if line.lower().startswith(("flags", "features")) and ":" in line:
            flags.update(line.split(":", 1)[1].split())
    return flags
