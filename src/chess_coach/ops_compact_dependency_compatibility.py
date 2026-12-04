"""Check the reviewed development-only dependency configuration."""

from .ops_compact_lock_delta import compatible_lock

COMPATIBILITY = "pytest-xdist-3.8.0-execnet-2.1.2-v1"
_PROJECT_LINE = b'  "pytest-xdist==3.8.0",\n'


def compatible(base, candidate):
    project = candidate["pyproject.toml"]
    groups = project.split(b"[dependency-groups]\n")
    if len(groups) != 2:
        return False
    section = groups[1].split(b"\n[", 1)[0]
    if section.count(b"dev = [\n") != 1:
        return False
    dev = section.split(b"dev = [\n", 1)[1].split(b"]", 1)[0]
    return (
        base[".python-version"] == candidate[".python-version"]
        and project.count(_PROJECT_LINE) == 1
        and dev.count(b'  "pytest-cov>=6.0",\n' + _PROJECT_LINE) == 1
        and project.replace(_PROJECT_LINE, b"", 1) == base["pyproject.toml"]
        and compatible_lock(base["uv.lock"], candidate["uv.lock"])
    )
