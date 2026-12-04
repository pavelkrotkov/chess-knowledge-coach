"""Compare independently checked mate and back-rank consequences."""


def _example(value, branch):
    result = value.get("branches", {}).get(branch, {})
    example = result.get("example")
    return example if isinstance(example, dict) else None


def _immediate(example):
    return any(
        isinstance(item, dict)
        and item.get("status") == "correct"
        and item.get("reason") == "immediate_checkmate"
        for item in example.get("alternatives", [])
    )


def matches(target, kind, value, branch):
    example = _example(value, branch)
    if example is None:
        return False
    pair = target["skill"], target["operation"]
    subtype = target.get("subtype")
    if pair == ("mate_in_one", "execute"):
        return kind == "mate" and subtype == "immediate_mate" and _immediate(example)
    if pair == ("back_rank", "prevent"):
        return _back_rank(example, subtype, kind)

    return False


def _back_rank(example, subtype, kind):
    observer, verdict = example.get("observer"), example.get("recorded_verdict")
    if not isinstance(observer, dict) or not isinstance(verdict, dict):
        return False
    origin = {"created_backrank": "newly_allowed", "anchored_backrank": "anchored_preexisting"}.get(
        subtype
    )
    reasons = {"no_immediate_checkmate_reply", "opponent_immediate_checkmate"}
    return kind == subtype and observer.get("origin") == origin and verdict.get("reason") in reasons
