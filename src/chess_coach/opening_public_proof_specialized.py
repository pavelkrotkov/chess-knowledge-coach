"""Select specialized public proof kinds without changing legacy requests."""

from .opening_public_discovery_defense_policy import MATE, MATERIAL
from .opening_public_discovery_defense_policy import select as discovery_defense
from .opening_public_discovery_mate_policy import select as discovery_mate
from .opening_public_forcing_policy import select as forcing_response
from .opening_public_pin_prevent_policy import select as pin_prevention
from .opening_public_proof_request import mate_defense as select_mate_defense
from .opening_public_skewer_prevention_policy import select as skewer_prevention


def select(
    kind,
    window,
    *,
    mate,
    forcing,
    discovery,
    pin,
    skewer=False,
    material_defense=False,
    mate_defense=False,
):
    for selected, handler in (
        (mate, select_mate_defense),
        (forcing, forcing_response),
        (discovery, discovery_mate),
        (pin, pin_prevention),
        (skewer, skewer_prevention),
    ):
        kind = handler(kind, selected, window)
    kind = discovery_defense(kind, material_defense, window, MATERIAL)
    return discovery_defense(kind, mate_defense, window, MATE)
