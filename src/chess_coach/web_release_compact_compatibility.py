"""Verify both compact source configurations before accepting v2."""

import hashlib

from .ops_compact_dependency_compatibility import compatible


def compatible_hashes(release, base, base_hashes, candidate_hashes):
    names = {"uv.lock", "pyproject.toml", ".python-version"}
    if set(base_hashes) != names or set(candidate_hashes) != names:
        return False
    contents = []
    for root, hashes in ((base, base_hashes), (release, candidate_hashes)):
        files = {}
        for name in names:
            path = root / "source" / name
            if path.is_symlink():
                return False
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != hashes[name]:
                return False
            files[name] = data
        contents.append(files)
    return compatible(*contents)
