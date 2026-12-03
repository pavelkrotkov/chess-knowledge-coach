"""Render a private branch exploration before final source checks."""

from flask import render_template

from .opening_queue_files import MAX_BYTES


def render(report):
    page = render_template("opening_explore.html", report=report)
    if "branch_targets" in report and len(page.encode()) > MAX_BYTES:
        raise ValueError("opening output limit")
    return page
