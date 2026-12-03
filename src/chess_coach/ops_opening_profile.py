"""Report a private opening profile without initializing the database."""

import os

from .opening_profile_cli_args import parse as parse_arguments
from .opening_profile_cli_report import preparation, prepare_public, report
from .opening_public_proof_window import validate_window
from .opening_public_skewer_prevention_cli_output import output, read


def main():
    args = parse_arguments()
    try:
        validate_window(args.proof_kind, args.fork_window)
        arguments = (
            args.project_root,
            os.environ["CHESS_SUBJECT"],
            args.game_id,
            args.position_id,
            args.alternative,
        )
        rendered = False
        if args.prepare_public:
            if args.reference != "recent":
                raise ValueError("recent reference required")
            value = prepare_public(
                *arguments,
                forks=args.prepare_public == "fork",
                fork_window=args.fork_window,
                prevent=args.prepare_public == "prevention",
                protection=args.prepare_public == "protection",
                capture_pv=args.prepare_public == "capture_pv",
                defense_pv=args.prepare_public == "defense_pv",
                **{
                    kind: args.proof_kind == kind
                    for kind in (
                        "mate",
                        "mate_defense",
                        "forcing_response",
                        "short_mate",
                        "back_rank",
                        "skewer",
                        "skewer_prevention",
                        "king_shelter",
                        "double_mate",
                        "discovery_mate",
                        "discovery_material_prevention",
                        "discovery_mate_prevention",
                        "discovery_material",
                        "discovery_opportunity",
                        "created_backrank",
                        "anchored_backrank",
                        "pin",
                        "pin_prevention",
                        "pawn_activity",
                        "rook_file",
                        "major_mate",
                        "pawn_endgame",
                    )
                },
            )
        elif args.recommendation_course:
            from .opening_recommendation_cli import report as recommendation

            value = recommendation(*arguments)
        elif args.preparation:
            value = preparation(*arguments)
        else:
            value, rendered = read(report, arguments, args)
        encoded = output(value, args.proof_kind, rendered)
    except Exception:
        raise SystemExit("Opening profile unavailable.") from None
    print(encoded)


if __name__ == "__main__":
    main()
