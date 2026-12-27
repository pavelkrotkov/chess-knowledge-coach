"""Bind a separately qualified fork fixture to one private release and socket."""

import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from .ops_paths import private_directory
from .ops_worker import _release_root
from .web_paths import socket_directory, socket_location
from .web_release import release_info

# Reserved by the qualified fixture. The proxy identity is independently
# pinned and is never used as the subject for an evidence query.
OWNER = "fixture_learner"
ACTOR = "fixture_reviewer"
CORPUS = "synthetic-fork-42"


def require(condition):
    if not condition:
        raise ValueError("isolated practice unavailable")


def identity(info):
    return info.st_dev, info.st_ino


def regular(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid())
    return info


def _mount(path):
    # Reject even same-device bind mounts on the private writable paths.
    fd = os.open(path, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        lines = Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
        (mount,) = [line.split()[1] for line in lines if line.startswith("mnt_id:")]
        return mount
    finally:
        os.close(fd)


def _directories(root, paths):
    # resolve() detects ancestor links, lstat() also rejects a final link.
    # Comparing mount IDs covers a bind whose source has no second hard link.
    mount = _mount(root)
    result = []
    for path in paths:
        require(private_directory(path).resolve(strict=True) == path and _mount(path) == mount)
        result.append(identity(path.lstat()))
    require(len(set(result)) == len(result))
    return result


@dataclass(frozen=True)
class Selection:
    project: str
    commit: str
    login: str
    origin: str

    # Derive every path. Supplying only one project prevents an alternate
    # database or a caller-selected transport from entering the app config.
    @property
    def runtime(self):
        return Path(self.project) / ".runtime"

    @property
    def root(self):
        return self.runtime / "synthetic"

    @property
    def database(self):
        return self.root / ".runtime/data/fork.sqlite"

    @property
    def socket(self):
        return self.runtime / "web.sock"

    @property
    def lock(self):
        return self.runtime / "web.sock.lock"


def transport(choice):
    require(re.fullmatch(r"[a-zA-Z0-9_.+@-]+", choice.login))
    require(re.fullmatch(r"https://[a-z0-9.-]+:8448", choice.origin))
    root = Path(choice.project)
    require(str(root.resolve(strict=True)) == choice.project and root == _release_root())
    require(not any(key.startswith("CHESS_") for key in os.environ))
    # Check both the worker venv marker and the actual loaded web module,
    # including the existing compact dependency validation when applicable.
    release = release_info()
    if release is None or release["commit"] != choice.commit:
        raise ValueError("unqualified practice release")
    directory = choice.runtime / "releases" / choice.commit
    require(Path(release["module_path"]).is_relative_to(directory))
    require(not directory.lstat().st_mode & 0o222)
    require(not regular(directory / "COMMIT").st_mode & 0o222)
    socket_directory(socket_location(root, str(choice.socket)))
    return _transport_ids(choice, directory)


def _transport_ids(choice, directory):
    runtime = choice.runtime
    paths = (runtime, runtime / "releases", directory, runtime / "data", runtime / "planning")
    ids = _directories(Path(choice.project), paths)
    # Unlike ordinary first startup this path needs the established lock.
    # The held descriptor is compared with this inode again inside layout().
    lock = regular(choice.lock)
    require(not lock.st_mode & 0o077 and _mount(choice.lock) == _mount(runtime))
    return [*ids, identity(regular(directory / "COMMIT")), identity(lock)]


def layout(choice, descriptor):
    # Both live directories must be real and distinct. Never enumerate their
    # contents. Even an otherwise valid compatibility or journal file in the
    # synthetic tree makes cold admission ambiguous.
    ids = transport(choice)
    require(ids[-1] == identity(os.fstat(descriptor)))
    runtime = choice.root / ".runtime"
    data, planning = runtime / "data", runtime / "planning"
    private = _directories(choice.runtime, [choice.root, runtime, data, planning])
    require(not set(private).intersection(ids))
    require(list(data.iterdir()) == [choice.database] and not any(planning.iterdir()))
    require(list(choice.root.iterdir()) == [runtime] and set(runtime.iterdir()) == {data, planning})
    info = regular(choice.database)
    require(not info.st_mode & 0o077 and _mount(choice.database) == _mount(data))
    require(0 < info.st_size <= 32 * 1024 * 1024)
    # Keep the order stable in the external seal. The lock descriptor
    # precedes the four fixture directories and the database is last.
    return [*ids, *private, identity(info)]


def seal(choice, ids):
    # The expected value comes from independent qualification, never from this launch.
    # The size check bounds this one cold read. Reject WAL format before
    # asking SQLite to interpret any schema or look for recovery companions.
    raw = choice.database.read_bytes()
    require(raw[:16] == b"SQLite format 3\0" and raw[18:20] == b"\x01\x01")
    # A different proxy login, release, project or owner requires new
    # qualification even for two stores with byte-identical content.
    fields = [
        choice.project,
        choice.commit,
        choice.login,
        choice.origin,
        OWNER,
        ACTOR,
        CORPUS,
        ids,
        hashlib.sha256(raw).hexdigest(),
    ]
    return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()
