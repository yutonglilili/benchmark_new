from __future__ import annotations

from . import PROTOCOL_VERSION


def health_payload(model_revision: str) -> dict[str, str]:
    return {
        "status": "ok",
        "protocol_version": PROTOCOL_VERSION,
        "model_revision": model_revision,
    }


__all__ = ["health_payload"]
