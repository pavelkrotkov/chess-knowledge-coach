"""Resolve one explicit private repertoire route and its options."""


def _options(args):
    options: dict[str, object] = {"revision": True} if args.revision_judgments else {}
    if args.prefer_less_new_material:
        options["preference"] = "less_new_material"
    if args.context_course is not None:
        options["choice"] = args.context_course
        if args.context_teaching:
            options["teaching"] = True
    return options


def resolve(args):
    if args.context_teaching and args.context_course is None:
        raise ValueError("ranked opening selection required")
    if args.prefer_less_new_material and not args.unfamiliar_contexts:
        raise ValueError("opening context preference requires unfamiliar contexts")
    modes = (
        args.unfamiliar_contexts,
        args.fork_nominations,
        args.revision_judgments,
        args.context_course is not None,
    )
    if sum(modes) > 1:
        raise ValueError("select one repertoire mode")
    report = _report(args)
    return report, _options(args) if report is not None else {}


def _report(args):
    if args.unfamiliar_contexts or args.context_course is not None:
        from .opening_context_cli import rendered

        return rendered
    if args.fork_nominations or args.revision_judgments:
        from .opening_fork_nomination_cli import rendered

        return rendered
    return None
