"""Enumerate and bound the original source-tree file candidates."""

from .style_projection_budget import Unavailable


def candidates_for(roots):
    return ((root, path) for root in roots for path in root.rglob("*"))


def filtered(candidates, check, limit):
    files = []
    for root, path in candidates:
        check()
        if path.suffix in {".py", ".html"}:
            files.append((root, path))
            if len(files) > limit:
                raise Unavailable("code file limit")
    return files
