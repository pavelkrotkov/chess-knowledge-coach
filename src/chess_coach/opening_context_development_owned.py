"""Collect later owned targets from the shared early-parent work account."""

from .opening_branch_targets_owned import collect as collect_targets
from .opening_profile_owned_control import control
from .style_time_candidates import verified
from .style_time_query import load_game


def collect(db, learner, scope, budget, account):
    if account is None:
        raise ValueError("early evidence cohort unavailable")
    with budget.scope(snapshot=False):
        game = load_game(db.connection, scope.occurrences[0].game_id)
        if verified(game, learner) != scope.color:
            raise ValueError("early evidence owner changed")
        nominal = control(game)
    owned, legacy = collect_targets(db, learner, scope, nominal, budget, account=account)
    observations = [
        {
            "evidence_id": item["id"],
            "game_id": item["game_id"],
            "position_id": item["position_id"],
            "game_key": item["game_key"],
            "observation_at": item["decision"]["observation_at"],
            "review": item["review"],
            "currentness": item["currentness"],
            "nominal_control": item["nominal_control"],
        }
        for item in (legacy or [])
        if item["outcome"] == "failure" and item["review"] == "accepted"
    ]
    owned.update(
        observations=observations,
        games=len({item["game_key"] for item in observations}),
        nominal_control=nominal,
    )
    return owned, nominal
