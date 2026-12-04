"""Compare the project's reviewed lock metadata."""

import re

from .ops_compact_lock_records import package_records

_LOCK_LINES = (
    (
        b"[package.dev-dependencies]\n",
        b'    { name = "pytest-cov" },\n',
        b'    { name = "pytest-xdist" },\n',
    ),
    (
        b"[package.metadata.requires-dev]\n",
        b'    { name = "pytest-cov", specifier = ">=6.0" },\n',
        b'    { name = "pytest-xdist", specifier = "==3.8.0" },\n',
    ),
)


def _project_lock(chunk):
    for header, previous, line in _LOCK_LINES:
        if chunk.count(header) != 1 or chunk.count(line) != 1:
            return None
        section = chunk.split(header, 1)[1].split(b"\n[", 1)[0]
        if section.count(b"dev = [\n") != 1:
            return None
        dev = section.split(b"dev = [\n", 1)[1].split(b"]", 1)[0]
        if dev.count(previous + line) != 1:
            return None
        chunk = chunk.replace(line, b"", 1)
    return chunk


def compatible_lock(base, candidate):
    candidate = package_records(candidate)
    if candidate is None:
        return False
    chunks = candidate.split(b"[[package]]")
    projects = [
        i
        for i, chunk in enumerate(chunks)
        if re.match(rb'\s*name = "chess-knowledge-coach"\n', chunk)
    ]
    if len(projects) != 1:
        return False
    index = projects[0]
    chunks[index] = _project_lock(chunks[index])
    return chunks[index] is not None and b"[[package]]".join(chunks) == base
