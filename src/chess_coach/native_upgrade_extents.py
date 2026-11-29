"""Recognize complete initialized extents without allocations beyond the file."""

import fcntl
import struct

FIEMAP = 0xC020660B
HEADER = struct.Struct("=QQIIII")
EXTENT = struct.Struct("=QQQQQIIII")
LAST = 1
BATCH = 128


def _extent(buffer, index, offset, size):
    start, physical, length, _, _, flags, _, _, _ = EXTENT.unpack_from(
        buffer, HEADER.size + index * EXTENT.size
    )
    # Unwritten, delayed, encoded or unknown mappings do not establish coverage.
    if start > offset or start + length <= offset or start + length > size:
        raise ValueError("initialized extent coverage unavailable")
    if not physical or flags & ~LAST:
        raise ValueError("initialized extent coverage unavailable")
    return start + length, bool(flags & LAST)


def _end(buffer, count, offset, size):
    last = False
    for index in range(count):
        offset, last = _extent(buffer, index, offset, size)
        if last and (index != count - 1 or offset != size):
            raise ValueError("initialized extent coverage unavailable")
    return offset, last


def initialized(raw, size, deadline):
    """Require initialized coverage and no extra extent past the source end."""
    offset, last = 0, False
    while not last:
        deadline.check()
        if offset >= size:
            raise ValueError("initialized extent coverage unavailable")
        buffer = bytearray(HEADER.size + BATCH * EXTENT.size)
        HEADER.pack_into(buffer, 0, offset, (1 << 64) - 1 - offset, 0, 0, BATCH, 0)
        fcntl.ioctl(raw.fileno(), FIEMAP, buffer, True)
        _, _, _, count, _, _ = HEADER.unpack_from(buffer)
        if count < 1 or count > BATCH:
            raise ValueError("initialized extent coverage unavailable")
        offset, last = _end(buffer, count, offset, size)
