"""Create a private browser application over the existing domain services."""

import secrets
from collections.abc import Callable
from pathlib import Path

from flask import Flask, request

from .objective_fork_avoidance_contract import VERSION as FORK_AVOIDANCE_VERSION
from .objective_fork_defense_contract import VERSION as FORK_DEFENSE_VERSION
from .web_assessment_history import assessment_history_views
from .web_coaching import coaching_views
from .web_config import validate_config
from .web_db import close_database
from .web_lesson_history import lesson_history_views
from .web_lessons import lesson_views
from .web_log_privacy import install as install_log_privacy
from .web_mate import mate_views
from .web_opening_experiment import opening_experiments
from .web_opening_profile import opening_profiles
from .web_pawn import pawn_views
from .web_pin_plan import pin_plan
from .web_practice import practice
from .web_practice_tools import practice_tools
from .web_probes import probe_views
from .web_protection_plan import protection_plan
from .web_purpose import purpose_views
from .web_recognition import recognition_views
from .web_recognition_progress import recognition_progress
from .web_recurrence import recurrence_views
from .web_related_backrank import related_backrank
from .web_related_capture import related_capture
from .web_related_created import related_created
from .web_related_discovery import related_discovery
from .web_related_fork import related_fork
from .web_related_fork_avoidance import related_fork_avoidance
from .web_related_fork_prevention import related_fork_prevention
from .web_related_mate import related_mate
from .web_related_pin import related_pin
from .web_related_protection import related_protection
from .web_repertoire import repertoire_views
from .web_security import install_security
from .web_short_mate_game import short_mate_game_views
from .web_style import style_views
from .web_tactical_course import tactical_course_views
from .web_unified_practice import unified_practice
from .web_views import views


def create_app(
    *,
    db_path: str | Path,
    subject: str,
    actor: str,
    corpus: str,
    login: str,
    origin: str,
    backend_host: str | None = None,
    project_root: str | Path | None = None,
    compatibility: bool = False,
) -> Flask:
    # The ordinary factory always validates HTTPS and binds the proxy identity.
    # A channel credential has no meaning here, even alongside a valid login.
    host = validate_config(subject, actor, corpus, login, origin)
    backend = host if backend_host is None else backend_host

    def authenticated():
        return (
            request.headers.get("Tailscale-User-Login") == login
            and request.host == backend
            and "X-Practice-Channel" not in request.headers
        )

    return _build_app(
        db_path=db_path,
        subject=subject,
        actor=actor,
        corpus=corpus,
        project_root=project_root,
        compatibility=compatibility,
        origin=origin,
        authenticated=authenticated,
    )


def _build_app(
    *,
    db_path: str | Path,
    subject: str,
    actor: str,
    corpus: str,
    project_root: str | Path | None,
    compatibility: bool,
    origin: str,
    authenticated: Callable[[], bool],
) -> Flask:
    # Both cold entry points install authentication before any view can open
    # a database. Each instance gets its own signing key and POST protection.
    app = Flask(__name__)
    install_log_privacy(app)
    app.config.update(
        SECRET_KEY=secrets.token_bytes(32),
        SESSION_COOKIE_NAME="__Host-chess_coach_session",
        SESSION_COOKIE_PATH="/",
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        MAX_CONTENT_LENGTH=16384,
        DB_PATH=str(db_path),
        SCHEMA_COMPAT=compatibility,
        PROJECT_ROOT=str(project_root) if project_root is not None else None,
        SUBJECT=subject,
        ACTOR=actor,
        CORPUS=corpus,
        FORK_DEFENSE_VERSION=FORK_DEFENSE_VERSION,
        FORK_AVOIDANCE_VERSION=FORK_AVOIDANCE_VERSION,
    )
    install_security(app, authenticated, origin)
    for related in (
        related_backrank,
        related_capture,
        related_created,
        related_discovery,
        related_fork,
        related_fork_prevention,
        related_fork_avoidance,
        related_mate,
        related_pin,
        related_protection,
    ):
        app.register_blueprint(related)
    app.register_blueprint(views)
    app.register_blueprint(coaching_views)
    app.register_blueprint(assessment_history_views)
    app.register_blueprint(lesson_views)
    app.register_blueprint(lesson_history_views)
    app.register_blueprint(mate_views)
    app.register_blueprint(pawn_views)
    app.register_blueprint(practice)
    app.register_blueprint(probe_views)
    app.register_blueprint(purpose_views)
    app.register_blueprint(practice_tools)
    app.register_blueprint(unified_practice)
    app.register_blueprint(repertoire_views)
    app.register_blueprint(opening_profiles)
    app.register_blueprint(protection_plan)
    app.register_blueprint(pin_plan)
    app.register_blueprint(opening_experiments)
    app.register_blueprint(recurrence_views)
    app.register_blueprint(recognition_views)
    app.register_blueprint(recognition_progress)
    app.register_blueprint(short_mate_game_views)
    app.register_blueprint(style_views)
    app.register_blueprint(tactical_course_views)

    app.teardown_appcontext(close_database)

    return app
