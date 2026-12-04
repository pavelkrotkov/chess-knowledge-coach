"""Recognize the one reviewed development-only dependency change."""

import hashlib
import re

_BLOCKS = {
    b"execnet": (
        "8d35613b475e09927dd3ed9b10421b0079dea2695586f1ca60776b89a9b7cafc",
        b"distlib",
        b"filelock",
    ),
    b"pytest-xdist": (
        "4212bc8cc2c09d42597226baacaa023caee8e39c0bda156438315e448bcf334f",
        b"pytest-cov",
        b"python-dateutil",
    ),
}


def package_records(candidate):
    for name, (digest, before, after) in _BLOCKS.items():
        pattern = rb"(?ms)^\[\[package\]\]\nname = \"" + name + rb"\"\n.*?(?=^\[\[package\]\]|\Z)"
        records = re.findall(pattern, candidate)
        if (
            len(records) != 1
            or hashlib.sha256(records[0][len(b"[[package]]") :]).hexdigest() != digest
        ):
            return None
        prefix, suffix = candidate.split(records[0], 1)
        prior = prefix.rsplit(b"[[package]]", 1)[-1]
        if not prior.startswith(b'\nname = "' + before + b'"\n'):
            return None
        if not suffix.startswith(b'[[package]]\nname = "' + after + b'"\n'):
            return None
        candidate = prefix + suffix
    return candidate
