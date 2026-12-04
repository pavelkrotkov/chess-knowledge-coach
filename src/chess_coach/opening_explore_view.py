"""Build the selected read-only repeated-branch view under one budget."""

from .opening_explore import explore
from .opening_explore_enrich import enrich
from .opening_explore_targets import attach


def report(db, root, learner, *, fork=False, revision=False, deadline=None, render=None):
    revision = revision or fork == "revision"
    options = {"deadline": deadline} if deadline is not None else {}
    result = explore(db, learner, **options)
    if not (fork in (True, "1") or revision):
        enrich(db, root, learner, result)
        return _render(result, render)
    confirm = attach(db, root, learner, result)
    result["_target_confirm"] = confirm
    if revision:
        from .opening_revision_judgments import judgments

        result["revision_judgments"] = judgments(db, root, learner, result)
    output = _render(result, render)
    if revision:
        from .opening_revision_output import finish

        finish(db, root, learner, result, confirm)
    else:
        confirm()
    return output


def _render(result, render):
    return render(result) if render is not None else result
