"""Run explicitly selected repertoire reports without initializing the database."""


def _report(args):
    modes = (
        args.unfamiliar_contexts,
        args.fork_nominations,
        args.revision_judgments,
        args.context_course is not None,
    )
    if sum(modes) > 1:
        raise ValueError("select one repertoire mode")
    if args.unfamiliar_contexts or args.context_course is not None:
        from .opening_context_cli import rendered

        return rendered
    if args.fork_nominations or args.revision_judgments:
        from .opening_fork_nomination_cli import rendered

        return rendered
    return None


def run(args):
    if args.command != "repertoire":
        return False
    if args.context_teaching and args.context_course is None:
        raise ValueError("ranked opening selection required")
    report = _report(args)
    if report is None:
        return False
    options = {"revision": True} if args.revision_judgments else {}
    if args.context_course is not None:
        options["choice"] = args.context_course
        if args.context_teaching:
            options["teaching"] = True
    print(report(args.project_root, args.learner, args.db, **options))
    return True
