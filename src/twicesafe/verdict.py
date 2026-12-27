"""Trial verdicts and claim-violation checks."""

from __future__ import annotations

from enum import Enum


class Verdict(Enum):
    SINGLE = "SINGLE"
    REJECTED = "REJECTED"
    DUPLICATED = "DUPLICATED"
    MISSING = "MISSING"
    UNVERIFIABLE = "UNVERIFIABLE"
    HARNESS_ERROR = "HARNESS_ERROR"


def claim_violation(*, idempotent_hint: bool, key_honoured: bool, verdict: Verdict) -> bool:
    if verdict is not Verdict.DUPLICATED:
        return False
    return idempotent_hint or key_honoured
