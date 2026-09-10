"""Canonical protocol labels for ASPIRE benchmark runs."""

from __future__ import annotations

from enum import Enum


class AspireProtocol(str, Enum):
    NATIVE = "aspire_native"
    FIX_DEVELOPMENT = "aspire_fix_loop"
    VALIDATION = "aspire_validation"
    HELDOUT = "aspire_heldout"
    EVOSEARCH_DEVELOPMENT = "aspire_evosearch_development"
    EVOSEARCH_VALIDATION = "aspire_evosearch_validation"
    EVOSEARCH_HELDOUT = "aspire_evosearch_heldout"
    ZERO_SHOT_TRANSFER = "aspire_zero_shot_transfer"


ASPIRE_PROTOCOL_CHOICES = tuple(protocol.value for protocol in AspireProtocol)


def development_protocol(evolutionary_search: bool) -> str:
    return (
        AspireProtocol.EVOSEARCH_DEVELOPMENT.value
        if evolutionary_search
        else AspireProtocol.FIX_DEVELOPMENT.value
    )


def validation_protocol(evolutionary_search: bool) -> str:
    return (
        AspireProtocol.EVOSEARCH_VALIDATION.value
        if evolutionary_search
        else AspireProtocol.VALIDATION.value
    )


def heldout_protocol(evolutionary_search: bool) -> str:
    return (
        AspireProtocol.EVOSEARCH_HELDOUT.value
        if evolutionary_search
        else AspireProtocol.HELDOUT.value
    )


__all__ = [
    "ASPIRE_PROTOCOL_CHOICES",
    "AspireProtocol",
    "development_protocol",
    "heldout_protocol",
    "validation_protocol",
]
