"""Independently rederive a conditional certificate under a fresh budget."""

import time

from .skewer_prevention_assess import assess
from .skewer_prevention_types import Certificate, Request, Result


def verify(request: Request, certificate: Certificate, *, deadline, clock=time.monotonic):
    """Recompute the whole proof under a fresh caller-owned clock and budget."""
    if type(certificate) is not Certificate or type(certificate.request) is not Request:
        return Result("refused", "invalid_certificate")
    result = assess(request, deadline=deadline, clock=clock)
    if result.status != "supported":
        return Result("ambiguous", "revalidation_unavailable")
    if result.certificate != certificate:
        return Result("refused", "certificate_mismatch")
    return Result("supported", "independently_verified", certificate)
