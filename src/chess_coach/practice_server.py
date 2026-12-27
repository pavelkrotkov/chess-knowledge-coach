"""Separate operator invocation with a private, independently pinned input on stdin."""

import json
import sys
from contextlib import contextmanager

from flask import abort, g, redirect, request, session, url_for
from waitress import serve

from .objective_fork_contract import MISS_VERSION
from .objective_status import inspect as verification_status
from .objective_worker import process
from .practice_boundary import ACTOR, CORPUS, OWNER, Selection, require, transport
from .practice_store import Store
from .recurrence_snapshot import read_snapshot
from .unified_fork_schedule import authorize
from .unified_session_state import session_row
from .web import create_app
from .web_practice_messages import move_notice
from .web_socket import browser_socket
from .web_unified_actions import _current
from .web_unified_identity import check_form

# Keep the factory and its endpoint names intact for template URL generation.
# No publication, repertoire, capture timing or general review endpoint may
# run here, including readers that have their own connection factories.
READ = {
    "views.plan",
    "views.library",
    "views.evidence_detail",
    "unified_practice.show_page",
    "static",
}
WRITE = {
    "unified_practice.begin",
    "unified_practice.move",
    "unified_practice.complete_learning",
    "unified_practice.request_hint",
    "unified_practice.reveal",
}


def _fork_only():
    require_source = request.form.getlist("source_type") == ["own-game"]
    scheduled = request.form.getlist("training") == ["1"]
    if not scheduled or not require_source or request.form.getlist("version") != [MISS_VERSION]:
        abort(403)


def _allow():
    if request.method == "POST":
        if request.endpoint not in WRITE:
            abort(403)
        if request.endpoint == "unified_practice.begin":
            _fork_only()
    elif request.method not in {"GET", "HEAD"} or request.endpoint not in READ:
        abort(403)
    # A standalone pawn_before also selects a family in render_library.
    if "pawn_before" in request.args or request.args.getlist("family") not in ([], ["fork"]):
        abort(403)


def _verified_move(db):
    # The view has checked the submitted attempt against the signed session.
    # A bounded worker turn can publish an older event or process nothing.
    try:
        result = verification_status(db, OWNER, session["unified_attempt"], request.form["event"])
    except ValueError:
        return False
    return result["status"] in {"correct", "incorrect"}


def _install(app, store):
    @app.before_request
    def select():
        # The real factory has already authenticated identity, Host, Origin and CSRF.
        _allow()
        if request.endpoint == "static":
            return
        # A single owner spans view dispatch, verification and DB close.
        # Security denials exit before acquiring this guard.
        store.serial.acquire()
        try:
            g.db = store.open()
            g.practice_open = True
        except BaseException:
            store.active = False
            store.serial.release()
            raise

    @app.template_global()
    def queued_fork(attempt):
        # Reconstruct the one active enrollment and its saved request on both
        # display and submit. The wait check replays the current source and event.
        try:
            with read_snapshot(g.db):
                authorize(g.db, session_row(g.db, attempt, OWNER), "wait")
        except ValueError:
            return False
        return True

    @app.before_request
    def check_queue():
        # Only this app handles the explicit queue action. An unmarked POST
        # still goes to the normal verified learning retry.
        if (
            request.endpoint != "unified_practice.complete_learning"
            or "check_queue" not in request.form
        ):
            return None
        attempt = _current()
        check_form(attempt)
        # CSRF and one exact attempt field are already required. No move,
        # event or other answer data belongs in this request.
        if request.form.getlist("check_queue") != ["1"] or len(request.form) != 3:
            abort(400)
        if not queued_fork(attempt):
            abort(409)
        # The read snapshot has ended, but select still holds the serial guard.
        # The queue may choose an older request. Redirect to the original attempt
        # so its own verification status decides whether to offer another turn.
        store.verify()
        process(g.db, OWNER, limit=1)
        return redirect(url_for("unified_practice.show_page", attempt=attempt), code=303)

    @app.after_request
    def identify_release(response):
        if (
            request.endpoint == "views.library"
            and request.method == "GET"
            and not request.query_string
            and response.status_code == 200
        ):
            # Recheck the installed module and COMMIT against the sealed pin
            # under the same request lock. Never serialize the release record.
            require(g.get("practice_open"))
            store.verify()
            response.headers["X-Chess-Release"] = store.choice.commit
        return response

    @app.after_request
    def verify_move(response):
        if request.endpoint == "unified_practice.move" and response.status_code == 303:
            store.verify()
            # Publication invokes the existing qualified completion. A verified
            # result without a grade still has its normal retry form.
            process(g.db, OWNER, limit=1)
            queued = session.get("unified_notice") == move_notice("needs_verification")
            if queued and _verified_move(g.db):
                session.pop("unified_notice")
        return response

    # Flask calls this even when the view or verification fails. Pop the
    # connection before the ordinary app-context cleanup runs.
    @app.teardown_request
    def release(error):
        if g.pop("practice_open", False):
            try:
                store.finish(g.pop("db"))
            except BaseException:
                store.active = False
                raise
            finally:
                store.serial.release()


@contextmanager
def application(choice, expected):
    # Only the fixed socket belongs to the worker release project.
    # All app and evidence paths are below the separate fixture root.
    before = transport(choice)
    with browser_socket(choice.socket) as descriptor:
        require(transport(choice) == before)
        store = Store(choice, descriptor, expected)
        try:
            app = create_app(
                db_path=choice.database,
                project_root=choice.root,
                subject=OWNER,
                actor=ACTOR,
                corpus=CORPUS,
                login=choice.login,
                origin=choice.origin,
                backend_host="localhost",
            )
            app.config.update(
                SYNTHETIC_PRACTICE=True,
                SESSION_COOKIE_NAME="__Host-chess_coach_synthetic",
            )
            _install(app, store)
            yield app
        finally:
            store.stop()


def main():
    # A positional private record cannot hide duplicate JSON object keys.
    # No option, service environment variable or HTTP field selects this mode.
    fields = json.load(sys.stdin)
    require(type(fields) is list and len(fields) == 5)
    require(all(type(value) is str and value.strip() == value and value for value in fields))
    project, commit, login, origin, expected = fields
    choice = Selection(project, commit, login, origin)
    with application(choice, expected) as app:
        serve(
            app,
            unix_socket=str(choice.socket),
            unix_socket_perms="600",
            max_request_body_size=16384,
            threads=1,
        )


if __name__ == "__main__":
    main()
