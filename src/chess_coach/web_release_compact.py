"""Recognize only the exact compact source and dependency layout."""

import json

from .ops_compact_dependency_marker import valid as _valid_marker
from .web_release_compact_base import base_path
from .web_release_compact_compatibility import compatible_hashes
from .web_release_compact_paths import hashes_match, site_matches


def _marker(release, module):
    marker_path = release / "DEPENDENCY_RELEASE"
    if marker_path.is_symlink() or marker_path.stat().st_mode & 0o222:
        return None
    if module != release / "source/src/chess_coach/web_release.py":
        return None
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    if not _valid_marker(marker):
        return None
    return marker


def _configuration_matches(release, base, marker):
    if marker["version"] == "compact-frozen-v1":
        return hashes_match(release, base, marker["hashes"])
    return compatible_hashes(release, base, marker["base_hashes"], marker["candidate_hashes"])


def valid(environment, release, module):
    try:
        marker = _marker(release, module)
        if marker is None:
            return False
        base = base_path(release, marker["commit"])
        return bool(
            base
            and _configuration_matches(release, base, marker)
            and site_matches(environment, release, base)
        )
    except (OSError, UnicodeError, ValueError, TypeError, KeyError):
        return False
