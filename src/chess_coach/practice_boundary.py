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
from .web_release import release_info

# Reserved by the qualified fixture. The proxy identity is independently
# pinned and is never used as the subject for an evidence query.
OWNER = "fixture_learner"
ACTOR = "fixture_reviewer"
CORPUS = "synthetic-fork-42"
LOOPBACK = "loopback-v1"
ROLE = "fixture_operator"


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
    phase: str
    # Only the internal loopback entry changes this default. In that mode
    # the login slot holds a constant role, never an asserted user identity.
    mode: str = "proxy"

    # Derive every path. Supplying only one project prevents an alternate
    # database or a caller-selected transport from entering the app config.
    @property
    def runtime(self):
        return Path(self.project) / ".runtime"

    @property
    def root(self):
        require(self.phase in {"verification", "exercise"})
        return self.runtime / f"synthetic-{self.phase}"

    @property
    def database(self):
        return self.root / ".runtime/data/fork.sqlite"

    @property
    def socket(self):
        return self.runtime / "practice.sock"

    @property
    def lock(self):
        return self.runtime / "practice.sock.lock"


def _selection(choice):
    # Match the entire wire origin, without URL normalization. Both modes
    # exclude the ordinary port and reuse the same cold release checks.
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    host = rf"{label}\.(?:{label}\.ts\.net|invalid)"
    require(choice.phase in {"verification", "exercise"})
    if choice.mode == LOOPBACK:
        require(choice.login == ROLE)
        prefix = r"http://127\.0\.0\.1"
    else:
        require(choice.mode == "proxy")
        require(re.fullmatch(r"[a-zA-Z0-9_.+@-]+", choice.login))
        prefix = rf"https://{host}"
    match = re.fullmatch(rf"{prefix}:([1-9][0-9]{{3,4}})", choice.origin)
    if match is None:
        raise ValueError("invalid practice origin")
    port = int(match[1])
    require(1024 <= port <= 65535 and port != 8448)


def transport(choice):
    _selection(choice)
    root = Path(choice.project)
    require(str(root.resolve(strict=True)) == choice.project and root == _release_root())
    require(not any(key.startswith(("CHESS_", "LICHESS_")) for key in os.environ))
    # Check both the worker venv marker and the actual loaded web module,
    # including the existing compact dependency validation when applicable.
    release = release_info()
    if release is None or release["commit"] != choice.commit:
        raise ValueError("unqualified practice release")
    directory = choice.runtime / "releases" / choice.commit
    require(Path(release["module_path"]).is_relative_to(directory))
    require(not directory.lstat().st_mode & 0o222)
    require(not regular(directory / "COMMIT").st_mode & 0o222)
    return _transport_ids(choice, directory)


def _transport_ids(choice, directory):
    runtime = choice.runtime
    # No lookup under ordinary data, planning or transport paths.
    paths = (runtime, runtime / "releases", directory)
    ids = _directories(Path(choice.project), paths)
    # Unlike ordinary first startup this path needs the established lock.
    # The held descriptor is compared with this inode again inside layout().
    lock = regular(choice.lock)
    require(stat.S_IMODE(lock.st_mode) == 0o600 and _mount(choice.lock) == _mount(runtime))
    return [*ids, identity(regular(directory / "COMMIT")), identity(lock)]


def layout(choice, descriptor):
    # Inspect only the selected fixture. Reject journals and compatibility
    # files even if they would otherwise be valid in an ordinary project.
    ids = transport(choice)
    require(ids[-1] == identity(os.fstat(descriptor)))
    runtime = choice.root / ".runtime"
    data, planning = runtime / "data", runtime / "planning"
    private = _directories(choice.runtime, [choice.root, runtime, data, planning])
    require(not set(private).intersection(ids))
    require(list(data.iterdir()) == [choice.database] and not any(planning.iterdir()))
    require(list(choice.root.iterdir()) == [runtime] and set(runtime.iterdir()) == {data, planning})
    info = regular(choice.database)
    require(stat.S_IMODE(info.st_mode) == 0o600 and _mount(choice.database) == _mount(data))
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
        choice.phase,
        OWNER,
        ACTOR,
        CORPUS,
        ids,
        hashlib.sha256(raw).hexdigest(),
    ]
    # Preserve the existing HTTPS seal byte for byte. A channel proof is
    # ephemeral and must never enter the selection or the qualification record.
    if choice.mode == LOOPBACK:
        fields.insert(0, LOOPBACK)
    return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()
