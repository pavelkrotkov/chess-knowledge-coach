"""Hold the pre-qualified practice lock and bind exactly one Unix socket."""

import os
import socket
import stat
from contextlib import contextmanager

from .practice_boundary import _mount, identity, require, transport
from .web_socket import _lock


@contextmanager
def exclusive(choice):
    before = transport(choice)
    # Never create a replacement. Check the opened inode before flock and
    # recheck the path under the lock, including its mount and link count.
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    descriptor = os.open(choice.lock, flags)
    try:
        require(identity(os.fstat(descriptor)) == before[-1])
        _lock(descriptor)
        require(transport(choice) == before)
        try:
            choice.socket.lstat()
        except FileNotFoundError:
            pass
        else:
            raise ValueError("practice socket path occupied")
        yield descriptor
    finally:
        os.close(descriptor)


def bound(path):
    info = path.lstat()
    require(stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid())
    require(stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1)
    require(_mount(path) == _mount(path.parent))
    return identity(info), info.st_ctime_ns


def _bind(listener, path):
    # Single-threaded cold start. Bind fails atomically on any occupant.
    # Avoid chmod through a path and the server's stale-socket removal.
    previous = os.umask(0o177)
    try:
        listener.bind(str(path))
    finally:
        os.umask(previous)


@contextmanager
def endpoint(path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        _bind(listener, path)
        original = bound(path)
        try:
            yield listener, original
        finally:
            # Only this invocation's own endpoint, still under the lock.
            listener.close()
            require(bound(path) == original)
            path.unlink()
