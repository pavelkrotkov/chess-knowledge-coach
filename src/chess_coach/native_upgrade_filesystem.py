"""Recognize the selected ext4 filesystem and allocation-unit witness."""

from pathlib import Path


def ext4(root, source):
    if root.stat().st_dev != source.stat().st_dev:
        raise ValueError("database must share the project filesystem")
    choices = []
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, separator, right = line.partition(" - ")
        if not separator:
            raise ValueError("filesystem mount information unavailable")
        mount = Path(
            left.split()[4].replace("\\040", " ").replace("\\011", "\t").replace("\\134", "\\")
        )
        if source.is_relative_to(mount):
            choices.append((len(mount.parts), right.split()[0]))
    if not choices or max(choices)[1] != "ext4":
        raise ValueError("unsupported database filesystem")
