"""Describe admitted objectives and explain how to use each chapter."""

from .course_gamebook import capture, mate


def objective(note, snapshot, kind):
    target = capture(snapshot) if kind == "capture" else None
    interactive = bool(target) if kind == "capture" else kind == "mate" and mate(snapshot)
    if target:
        goal = f"Capture the {target} and win material."
    elif interactive:
        goal = "Checkmate in one move."
    elif kind in {"fork", "protection", "back_rank_defense"}:
        # These worked lines do not claim every alternative is graded.
        goal = {
            "fork": "Find a move that attacks two valuable targets, then check their forcing replies.",
            "protection": "Replay the recorded defense; other defenses may also work.",
            "back_rank_defense": "Replay the checked immediate-mate defense; other risks remain unknown.",
        }[kind]
    elif kind == "capture":
        goal = "Follow the recorded material-gain line."
    else:
        goal = "Study the recorded mating idea."
    return f"Goal: {goal} {note}".strip(), interactive


def prompt(note, color, gamebook):
    if gamebook:
        prefix = f"Interactive exercise. You play {color.capitalize()}."
        instruction = (
            "Select Preview below the board. Your move is checked automatically. "
            "A correct move finishes the exercise with Play again and, when available, "
            "Next chapter. The message is Correct. Exercise complete. or Lichess's "
            "checkmate result; a nonmatching move asks you to retry."
        )
    else:
        prefix = f"Worked example, ungraded. You follow {color.capitalize()}'s recorded line."
        instruction = (
            "Use the move controls to step through the recorded line; other moves are not "
            "judged here. Preview is used for the interactive chapters."
        )
    return f"{prefix} {note} {instruction}"


def chapter_title(title, color, gamebook):
    label = f"Play {color.capitalize()} (Preview)" if gamebook else f"Example {color.capitalize()}"
    return f"{label}: {title}"


def attribution(db, source_type, version, snapshot):
    if source_type == "public":
        provenance = snapshot["provenance"]
        return "Source: {}. License: {}.".format(provenance["attribution"], provenance["license"])
    row = db.connection.execute(
        "SELECT source FROM puzzle_corpora WHERE version=?", (version,)
    ).fetchone()
    if row and row[0].startswith("https://database.lichess.org/"):
        return "Source: Lichess open puzzle database, CC0."
    return "Source: practice puzzle library."


def challenge(choice, *, protection=False):
    if choice["kind"] == "protection" and protection:
        return "/plan/protection/finder"
    if choice["kind"] == "capture":
        return f"/decisions/{choice['position_id']}/related-captures"
    destinations = {
        "back_rank_defense": "related-backrank-defenses",
        "fork": "related-forks/find-verified",
        "mate": "related-mates",
        "short_mate": "related-mates",
    }
    if choice["kind"] in destinations:
        return "/evidence/{}/{}".format(choice["evidence_id"], destinations[choice["kind"]])
    return None


def thematic_note(rating, lower, upper, limited, exposure, first):
    return (
        "Thematic defensive practice, not a matched test of the same mechanism. "
        f"Follow the supplied defensive line from {first}; "
        "other legal moves and later risks are ungraded. "
        f"Difficulty {rating}, selected from {lower}-{upper}; "
        f"bounded corpus scan {'limited' if limited else 'complete'}. "
        "Recorded owned positions, practice and known prior deliveries are excluded. "
        f"Delivered-material coverage: {exposure.replace('_', ' ')}. "
        "Earlier or external exposure may be unknown. "
        "Source: Lichess open puzzle database, CC0."
    )
