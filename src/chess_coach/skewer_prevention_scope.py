"""Restrict final roots to known, quiet, nonterminal histories."""


def supported(board):
    return (
        board.is_valid()
        and not board.is_check()
        and board.ep_square is None
        and not board.is_repetition(2)
        and not board.is_game_over(claim_draw=True)
    )
