"""Read a source-current prepared projection without recomputing proofs."""

import sqlite3
import time
from contextlib import nullcontext

from .opening_profile_cli_db import private_database
from .opening_public_proof_files import latest, observe_slots
from .style_projection_budget import Budget
from .style_projection_capture import capture
from .style_projection_contract import PREFIX, READ_SECONDS, VERSION
from .style_projection_contract import key as binding_key
from .style_projection_read_finish import selected_result
from .tactical_study_path import planning


def read(root, learner, *, database=None, deadline=None, render=None, observe=None):
    cutoff = time.monotonic() + READ_SECONDS
    deadline = min(deadline, cutoff) if deadline is not None else cutoff
    budget = Budget(deadline)
    try:
        directory, _ = planning(root, learner)
        with private_database(root, learner, database=database) as db:
            binding, _, engines, generation, identity = capture(db, learner, budget)
            key = binding_key(binding, learner)
            watch = None
            if observe is not None:
                from .style_projection_watch import Watch

                watch = Watch()
            with observe_slots(watch.observe) if watch is not None else nullcontext():
                value = latest(directory, key, prefix=PREFIX)
            return selected_result(
                db,
                engines,
                binding,
                budget,
                generation,
                identity,
                value,
                render,
                deadline,
                watch,
                observe,
                VERSION,
            )

    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, TimeoutError):
        return None
