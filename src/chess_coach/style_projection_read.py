"""Read a source-current prepared projection without recomputing proofs."""

import sqlite3
import time

from .opening_profile_cli_db import private_database
from .opening_public_proof_files import latest
from .style_projection_budget import Budget
from .style_projection_capture import capture
from .style_projection_confirm import confirmed
from .style_projection_contract import PREFIX, READ_SECONDS, VERSION
from .style_projection_contract import key as binding_key
from .style_projection_size import check as check_size
from .tactical_study_path import planning


def read(root, learner, *, database=None, deadline=None, render=None):
    cutoff = time.monotonic() + READ_SECONDS
    deadline = min(deadline, cutoff) if deadline is not None else cutoff
    budget = Budget(deadline)
    try:
        directory, _ = planning(root, learner)
        with private_database(root, learner, database=database) as db:
            binding, _, engines, generation, identity = capture(db, learner, budget)
            key = binding_key(binding, learner)
            value = latest(directory, key, prefix=PREFIX)
            if value is None or value.get("version") != VERSION:
                return None
            check_size(value)
            result = render(value, deadline) if render is not None else value
            if result is None:
                return None
            return confirmed(db, engines, binding, budget, generation, identity, result)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, TimeoutError):
        return None
