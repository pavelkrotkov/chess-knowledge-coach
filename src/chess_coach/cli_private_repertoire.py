"""Run explicitly selected repertoire reports without initializing the database."""

from .cli_private_repertoire_route import resolve


def run(args):
    if args.command != "repertoire":
        return False
    report, options = resolve(args)
    if report is None:
        return False
    print(report(args.project_root, args.learner, args.db, **options))
    return True
