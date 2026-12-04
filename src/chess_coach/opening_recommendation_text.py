"""Add bounded evidence and uncertainty to one chosen worked line."""

import io

import chess.pgn

from .opening_recommendation_sources import details as source_details


def note(choice, item, report):
    judgments = report["revision_judgments"]
    nomination = report["fork_nomination"]
    source = nomination.get("source")
    fit = item.get("fit", {}).get("status", "unknown").replace("_", " ")
    development = item.get("development", {}).get("status", "unknown")
    history = item.get("preparation", {}).get("history", {})
    unseen = (
        history.get("not_seen_edges")
        if source
        else history.get("branches", {}).get("alternative", {}).get("not_seen_edges")
    )
    count = "unknown" if unseen is None else str(unseen)
    alternatives = ", ".join(
        "{}: {}".format(row["choice"]["san"], row["admission"]["status"])
        for row in judgments["alternatives"]
    )
    san = choice["san"]
    details = source_details(nomination, judgments, item)
    label = "fork-development evidence" if source else "targeted experiment evidence"
    edges = "Preparation edges" if source else "Alternative edges"
    return (
        f"Selected by the learner: {san}. Conditional fit: {fit}; "
        f"{label}: {development}. {edges} not seen in the checked "
        f"sample: {count}. Compared alternatives: {alternatives}. These bounded observations "
        "do not establish opening causation, personal preference, or mastery. Unchecked work "
        "remains unknown; a provisional example is a learning experiment, not a diagnosis. "
        "Current all-root admission uses the existing 50 centipawn bounds. " + details
    )


def annotate(chapter, text):
    game = chess.pgn.read_game(io.StringIO(chapter["pgn"]))
    if game is None or game.errors:
        raise ValueError("opening course unavailable")
    game.comment = f"{game.comment} {text}".strip()
    return {**chapter, "pgn": str(game)}
