"""Build and validate compact dependency marker versions."""

import re
import sys

from .ops_compact_dependency_compatibility import COMPATIBILITY


def create(commit, hashes):
    marker = {"commit": commit, "python": list(sys.version_info[:3])}
    if "compatibility" in hashes:
        marker.update({"version": "compact-frozen-v2", **hashes})
    else:
        marker.update({"version": "compact-frozen-v1", "hashes": hashes})
    return marker


def valid(marker):
    if not isinstance(marker, dict):
        return False
    version = marker.get("version")
    if version == "compact-frozen-v1":
        keys = {"version", "commit", "hashes", "python"}
    elif version == "compact-frozen-v2":
        keys = {"version", "commit", "base_hashes", "candidate_hashes", "compatibility", "python"}
        if marker.get("compatibility") != COMPATIBILITY:
            return False
    else:
        return False
    return (
        set(marker) == keys
        and re.fullmatch(r"[0-9a-f]{40}", marker["commit"]) is not None
        and marker["python"] == list(sys.version_info[:3])
    )
