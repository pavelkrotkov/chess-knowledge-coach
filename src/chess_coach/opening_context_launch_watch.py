"""Watch exact context artifacts, indexes and exposure inputs."""

from itertools import chain, islice
from pathlib import Path

from .opening_context_fork_binding import key as fork_key
from .opening_context_fork_binding import legacy_key as legacy_fork_key
from .opening_context_fork_binding import selected
from .opening_fit_context_index import INDEX_NAME as CONTEXT_INDEX
from .opening_profile_index import INDEX_NAME
from .opening_public_comparison_read import key as comparison_key
from .opening_public_comparison_read import legacy_key as legacy_comparison_key
from .opening_public_proof_files import ATTEMPTS, _path
from .tactical_study_intents import MAX_INTENTS
from .tactical_study_path import planning


def paths(root, subject, parent, *, include_intents=True):
    directory, _ = planning(root, subject)
    config = Path(root) / ".runtime" / "config.env"
    result = [
        directory,
        directory / INDEX_NAME,
        directory / CONTEXT_INDEX,
        config,
        config.resolve(),
    ]
    for item in parent["items"]:
        selection = item["selection"]
        addresses = (
            comparison_key(selection),
            legacy_comparison_key(selection),
            fork_key(selection),
            legacy_fork_key(selection),
        )
        for address in addresses:
            result.extend(_path(directory, address, attempt) for attempt in range(ATTEMPTS))
        payload = selected(directory, addresses[0], addresses[1])
        if payload is not None:
            try:
                engine = Path(payload["configuration"]["engine_path"])
            except (KeyError, TypeError):
                raise ValueError("public engine unavailable") from None
            result.extend((engine, engine.resolve()))
    if include_intents:
        result.extend(_intents(directory))
    return result


def _intents(directory):
    paths = list(
        islice(
            chain(
                directory.glob("tactical-study-*-intent.json"),
                directory.glob("opening-study-*-intent.json"),
            ),
            MAX_INTENTS + 1,
        )
    )
    if len(paths) > MAX_INTENTS:
        raise ValueError("exposure inputs unavailable")
    return [*sorted(paths), directory / "poc-study-336-intent.json"]
