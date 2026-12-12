"""Keep fork-defense sources and their training receipts private to the learner."""

from flask import abort, current_app, render_template

from .evidence_review_state import evidence_row
from .learner_identity import normalize_identity


def _visible(row):
    if (row["skill"], row["operation"]) != ("fork", "prevent"):
        return True
    return normalize_identity(row["subject"]) == normalize_identity(current_app.config["SUBJECT"])


def require_visible(db, evidence_id):
    if not _visible(evidence_row(db, evidence_id)):
        abort(404)


def page(rows):
    # Advance by the bounded input page even when every row was private.
    after = rows[-1]["id"] if len(rows) == 100 else None
    return render_template("evidence_list.html", rows=[r for r in rows if _visible(r)], after=after)
