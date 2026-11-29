"""Bind the reviewed application to the executed schema migration closure."""

import ast
import hashlib
from pathlib import Path

# db_recent imports these transitive schema helpers when its module loads.
IMPORTS = {
    "db",
    "db_versioning",
    "db_migrations",
    "db_evidence",
    "db_recent",
    "puzzle_import_triggers",
    "mastery_schema_guard",
    "style_time_ddl",
    "style_time_projection",
    "purpose_schema_ddl",
    "learner_identity",
    "learner_time",
}


def _modules(directory):
    tree = ast.parse((directory / "db_recent.py").read_text())
    imports = {
        node.module for node in tree.body if isinstance(node, ast.ImportFrom) and node.level == 1
    }
    return sorted(IMPORTS | imports)


def _release(root, commit):
    if len(commit) != 40 or any(char not in "0123456789abcdef" for char in commit):
        raise ValueError("application identity unavailable")
    release = root / ".runtime" / "releases" / commit
    if release.is_symlink() or (release / "COMMIT").read_text().strip() != commit:
        raise ValueError("application identity unavailable")
    return release


def application(root, commit, deadline):
    """Require byte-identical reviewed schema and version migration sources."""
    release = _release(root, commit)
    reviewed = release / "source" / "src" / "chess_coach"
    running = Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for name in _modules(reviewed):
        deadline.check()
        old, new = reviewed / f"{name}.py", running / f"{name}.py"
        if old.is_symlink() or new.is_symlink() or old.read_bytes() != new.read_bytes():
            raise ValueError("application migration closure changed")
        digest.update(name.encode() + b"\0" + hashlib.sha256(old.read_bytes()).digest())
    return digest.hexdigest()
