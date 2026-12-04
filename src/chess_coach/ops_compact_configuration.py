"""Compare dependency configuration with both exact Git revisions."""

import hashlib
import subprocess

from .ops_compact_dependency_compatibility import COMPATIBILITY, compatible


def _git_file(root, commit, name):
    result = subprocess.run(
        ["git", "show", f"{commit}:{name}"], cwd=root, capture_output=True, check=True
    )
    return result.stdout


def _base_file(root, base, commit, name):
    path = base / "source" / name
    if path.is_symlink() or not path.is_file():
        raise ValueError("dependency source configuration unavailable")
    data = path.read_bytes()
    if data != _git_file(root, commit, name):
        raise ValueError("dependency configuration changed")
    return data


def configuration(root, base, base_commit, commit):
    base_files, candidate_files = {}, {}
    for name in ("uv.lock", "pyproject.toml", ".python-version"):
        data = _base_file(root, base, base_commit, name)
        base_files[name] = data
        candidate_files[name] = _git_file(root, commit, name)
    base_hashes = {name: hashlib.sha256(data).hexdigest() for name, data in base_files.items()}
    if base_files == candidate_files:
        return base_hashes
    if not compatible(base_files, candidate_files):
        raise ValueError("dependency configuration changed")
    return {
        "compatibility": COMPATIBILITY,
        "base_hashes": base_hashes,
        "candidate_hashes": {
            name: hashlib.sha256(data).hexdigest() for name, data in candidate_files.items()
        },
    }
