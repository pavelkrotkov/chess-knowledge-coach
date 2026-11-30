"""Run the existing bounded worker with a project-contained database."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .cli import main as cli_main
from .recovery_capacity import PROJECT_LIMIT, RESERVE, allocated
from .recovery_deadline import Deadline
from .schema_compat import configured
from .web_paths import inside


def database_path() -> Path:
    root = project_root()
    if root != _release_root():
        raise ValueError("worker project root does not match its installed release")
    data = (root / ".runtime" / "data").resolve(strict=True)
    if not data.is_relative_to(root):
        raise ValueError("worker data directory must be within the selected project")
    database = inside(data, os.environ["CHESS_DB"], existing=True)
    return database


def project_root() -> Path:
    return Path(os.environ["CHESS_PROJECT_ROOT"]).resolve(strict=True)


# This is a provisional allowance, not a filesystem quota. Rollout measures
# the actual first cycle before relying on its headroom for later schedules.
WORKING_BYTES = 256 * 1024**2


def admit_storage(root: Path) -> bool:
    try:
        usage = allocated(root, Deadline(8))
        free = shutil.disk_usage(root).free
    except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
        usage, free = PROJECT_LIMIT, 0
    if usage + WORKING_BYTES + RESERVE > PROJECT_LIMIT or free < WORKING_BYTES + RESERVE:
        print(json.dumps({"status": "deferred", "detail": "storage_capacity"}))
        return False
    return True


def main() -> None:
    path = database_path()
    if not admit_storage(project_root()):
        return
    sys.argv = ["chess-coach", "--db", str(path), "process-pipeline"]
    cli_main(compatibility=configured(path), capture_root=_release_root())


def _release_root() -> Path:
    release = Path(sys.prefix).resolve().parent
    if release.parent.name != "releases" or release.parent.parent.name != ".runtime":
        raise ValueError("worker must use a prepared release environment")
    if (release / "COMMIT").read_text().strip() != release.name:
        raise ValueError("worker release marker does not match its path")
    return release.parent.parent.parent


if __name__ == "__main__":
    main()
