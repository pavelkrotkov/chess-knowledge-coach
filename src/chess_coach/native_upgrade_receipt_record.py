"""Validate the root-attested historical restore event."""


def _event(value, consent):
    expected = ("offline-pair-full-restore-v1", "verified", 0, False, True, consent)
    fields = (
        "kind",
        "status",
        "returncode",
        "timed_out",
        "owned_process_group_empty",
        "consent_packet_sha256",
    )
    if tuple(value[key] for key in fields) != expected:
        raise ValueError("restore event unavailable")
    if type(value["returncode"]) is not int or type(value["timed_out"]) is not bool:
        raise ValueError("restore event unavailable")
    if type(value["owned_process_group_empty"]) is not bool:
        raise ValueError("restore event unavailable")


def validate(value, source, consent):
    _event(value, consent)
    item = value["restored"]
    info = source.stat()
    names = ("device", "inode", "size", "mtime_ns", "ctime_ns")
    expected_identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    if item["path"] != str(source) or tuple(item[key] for key in names) != expected_identity:
        raise ValueError("restored database identity changed")
