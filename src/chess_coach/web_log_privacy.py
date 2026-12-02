"""Keep private web request values out of app and server diagnostics."""

import logging

from flask import Flask


class _PrivateWebLog(logging.Filter):
    def __init__(self, *, server: bool):
        super().__init__()
        self.server = server

    def filter(self, record: logging.LogRecord) -> bool:
        if not self.server:
            event = (
                "web_response_finalization_failed"
                if record.funcName == "finalize_request"
                else "web_request_failed"
            )
        elif record.funcName == "service":
            event = (
                "web_client_disconnected"
                if record.levelno < logging.ERROR
                else "web_serving_failed"
            )
        elif record.funcName == "handler_thread":
            event = "web_dispatch_failed"
        else:
            event = "web_transport_event"
        record.msg = event
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


def install(app: Flask) -> None:
    for logger, server in ((app.logger, False), (logging.getLogger("waitress"), True)):
        if not any(isinstance(item, _PrivateWebLog) for item in logger.filters):
            logger.addFilter(_PrivateWebLog(server=server))
