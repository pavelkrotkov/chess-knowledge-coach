"""Run the private browser application behind Tailscale Serve."""

import faulthandler
import os
from pathlib import Path

from waitress import serve

from .db import Database
from .schema_compat import configured
from .web import create_app
from .web_paths import inside, socket_directory, socket_location
from .web_socket import browser_socket


def main() -> None:
    faulthandler.enable(all_threads=True)
    root = Path(os.environ["CHESS_PROJECT_ROOT"]).resolve(strict=True)
    db_path = inside(root, os.environ["CHESS_DB"], existing=True)
    socket = socket_location(root, os.environ["CHESS_WEB_SOCKET"])
    socket_directory(socket)
    compatibility = configured(db_path)
    app = create_app(
        db_path=db_path,
        project_root=root,
        subject=os.environ["CHESS_SUBJECT"],
        actor=os.environ["CHESS_REVIEW_ACTOR"],
        corpus=os.environ["CHESS_CORPUS"],
        login=os.environ["CHESS_TAILSCALE_LOGIN"],
        origin=os.environ["CHESS_WEB_ORIGIN"],
        backend_host="localhost",
        compatibility=compatibility,
    )
    db = Database(db_path, compatibility=compatibility)
    try:
        db.initialize()
    finally:
        db.close()
    with browser_socket(socket):
        serve(app, unix_socket=str(socket), unix_socket_perms="600", max_request_body_size=16384)


if __name__ == "__main__":
    main()
