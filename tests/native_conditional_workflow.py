"""Exercise conditional admission against a real synthetic pair and restore."""

import hashlib
import json
import os
import resource
import shutil
import signal
import sqlite3
import subprocess
import sys
from pathlib import Path


def _run(argv):
    child = subprocess.Popen(
        argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True
    )
    try:
        stdout, stderr = child.communicate(timeout=90)
    except subprocess.TimeoutExpired:
        os.killpg(child.pid, signal.SIGKILL)
        child.communicate()
        raise
    try:
        os.killpg(child.pid, 0)
    except ProcessLookupError:
        pass
    else:
        os.killpg(child.pid, signal.SIGKILL)
        raise AssertionError("synthetic command group still exists")
    return child.returncode, stdout, stderr


def _json(output, error):
    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"invalid child JSON; stderr: {error}") from exc


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _application(root):
    import chess_coach
    from chess_coach.native_upgrade_binding import _modules

    source = Path(chess_coach.__file__).resolve().parent
    commit = "a" * 40
    release = root / ".runtime" / "releases" / commit
    target = release / "source" / "src" / "chess_coach"
    target.mkdir(parents=True)
    (release / "COMMIT").write_text(commit + "\n")
    for name in _modules(source):
        shutil.copyfile(source / f"{name}.py", target / f"{name}.py")
    return commit


def _receipt(root, restored, metadata, log, consent):
    info = restored.stat()
    receipt = root / "conditional-restore-receipt.json"
    value = {
        "kind": "offline-pair-full-restore-v1",
        "status": "verified",
        "returncode": 0,
        "timed_out": False,
        "owned_process_group_empty": True,
        "restored": {
            "path": str(restored),
            "device": info.st_dev,
            "inode": info.st_ino,
            "size": info.st_size,
            "mtime_ns": info.st_mtime_ns,
            "ctime_ns": info.st_ctime_ns,
        },
        "pair_metadata": {"path": str(metadata), "sha256": _sha(metadata)},
        "log": {"path": str(log), "sha256": _sha(log)},
        "consent_packet_sha256": consent,
    }
    receipt.write_text(json.dumps(value))
    return receipt


def _supported(root, restored, witness):
    from chess_coach.native_upgrade_available_memory import available
    from chess_coach.native_upgrade_build import supported
    from chess_coach.native_upgrade_filesystem import ext4
    from chess_coach.native_upgrade_memory import ADDRESS_BYTES, HOST_RESERVE

    with sqlite3.connect(":memory:") as connection:
        if not supported(connection):
            return False
    try:
        ext4(root, restored)
    except (OSError, ValueError):
        return False
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    enough = all(
        value == resource.RLIM_INFINITY or value >= ADDRESS_BYTES for value in (soft, hard)
    )
    return (
        enough
        and available() >= ADDRESS_BYTES + HOST_RESERVE
        and witness.stat().st_blocks * 512 == 4096
    )


def exercise(root, restored, first, second, metadata, output, original):
    log = root / "conditional-restore.log"
    log.write_text(output)
    commit = _application(root)
    consent = hashlib.sha256(b"synthetic maintenance consent").hexdigest()
    receipt = _receipt(root, restored, metadata, log, consent)
    witness = root / "conditional-unit-witness.bin"
    with witness.open("wb") as stream:
        stream.write(b"x" * 4096)
        stream.flush()
        os.fsync(stream.fileno())
    argv = [
        sys.executable,
        "-I",
        "-B",
        "-m",
        "chess_coach.native_upgrade_admit",
        str(restored),
        "--project-root",
        str(root),
        "--pair-a",
        str(first),
        "--pair-b",
        str(second),
        "--pair-metadata",
        str(metadata),
        "--restore-receipt",
        str(receipt),
        "--receipt-sha256",
        _sha(receipt),
        "--consent-sha256",
        consent,
        "--allocation-witness",
        str(witness),
        "--application-commit",
        commit,
        "--witness-fsynced",
    ]
    code, output, error = _run(argv)
    report = _json(output, error)
    assert (code, report["status"]) in {(0, "conditional"), (1, "unknown")}, error
    if _supported(root, restored, witness):
        assert code == 0, error
    assert not report["activation_allowed"]
    assert restored.read_bytes() == original
    if code == 0:
        assert report["physical_pair_current"] and report["full_restore_attested"]
        assert report["max_page_count"] >= report["page_count"]
        argv[argv.index("--consent-sha256") + 1] = "f" * 64
        status, rejected, error = _run(argv)
        refusal = _json(rejected, error)
        assert status == 1 and refusal["status"] == "unknown"
        assert restored.read_bytes() == original
    return code == 0
