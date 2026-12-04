"""Prepare source-bound immediate-mate defenses on both public branches."""

from functools import partial

import chess

from .back_rank_defense import MAX_NODES
from .back_rank_scan import MAX_MOVES
from .objective_defense_judge import VERSION as JUDGE_VERSION
from .objective_defense_scan import MAX_NODES as JUDGE_NODES
from .opening_full_history_build import TRANSFORM
from .opening_public_created_backrank_coverage import COUNTS, collect
from .opening_public_defense_observer import VERSION as OBSERVER_VERSION
from .opening_public_fork_later import branches
from .opening_public_fork_windows import WINDOW
from .opening_public_mate_coverage import coverage, finish, unavailable
from .opening_public_mate_defense_game import inspect
from .opening_public_proof_coverage import _selected
from .opening_public_proof_source import MAX_GAMES

VERSION = "public-opening-immediate-mate-defense-v1"


def policy(identity, sha, window):
    if window not in {"initial", "continuation"}:
        raise ValueError("invalid mate defense window")
    config = {
        "version": VERSION,
        "observer": OBSERVER_VERSION,
        "judge": JUDGE_VERSION,
        "origin": "exact-mate-uci",
        "observer_node_limit": MAX_NODES,
        "observer_reply_limit": MAX_MOVES,
        "judge_node_limit": JUDGE_NODES,
        "judge_reply_limit": MAX_MOVES,
        "window": window,
        "positions": WINDOW,
        "games_per_branch": MAX_GAMES,
        "index_sha256": sha,
        "transform": TRANSFORM,
        "chess_version": chess.__version__,
    }
    return {
        **identity,
        "version": VERSION,
        "policy": {**identity["policy"], "mate_defense": config},
    }


def branch(db, binding, move, deadline, *, start):
    if binding["control"] == "unknown":
        return unavailable("nominal_context_unknown")
    found = _selected(db, binding, move, deadline)
    if found is None:
        return unavailable("deadline")
    rows, context = found
    selected = rows[:MAX_GAMES]
    result = coverage(context, selected, len(rows) > MAX_GAMES, binding, kind="mate_defense")
    result.update(dict.fromkeys((*COUNTS, "unfinished_games"), 0))
    result.update(examples=[], counts_scope="returned_game_inspections_including_partial")
    collect(db, selected, binding, move, start, deadline, result, inspector=inspect)
    result["applicable"] = len(result["examples"])
    result["applicability_unknown"] = len(selected) - result["applicable"]
    return finish(result)


def evaluate(index, identity, start, deadline):
    binding = {**identity, "index_sha256": identity["policy"]["mate_defense"]["index_sha256"]}
    result, sample = branches(index, binding, deadline, brancher=partial(branch, start=start))
    return result, sample, None
