"""Dispatch existing private reads and the bounded integrated comparison."""

from .opening_profile_cli_report import preparation, report
from .opening_public_skewer_prevention_cli_output import read


def read_mode(args, arguments, started):
    if args.integrated:
        if args.reference != "recent":
            raise ValueError("recent reference required")
        from .opening_integrated_cli import report as integrated_report

        return integrated_report(*arguments, deadline=started + 12), True
    if args.recommendation_course:
        from .opening_recommendation_cli import report as recommendation
        from .opening_recommendation_preview import SECONDS

        return recommendation(*arguments, deadline=started + SECONDS), True
    if args.preparation:
        return preparation(*arguments), False
    return read(report, arguments, args)
