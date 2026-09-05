from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Literal, Mapping

import yaml


@dataclass(frozen=True)
class ServiceSpec:
    service_id: str
    mode: Literal["managed", "external"]
    base_url: str
    health_path: str = "/health"
    command: tuple[str, ...] = ()
    startup_timeout_s: float = 120.0
    request_timeout_s: float = 30.0
    protocol_version: str = "1"
    model_revision: str = "unknown"
    environment: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.mode == "managed" and not self.command:
            raise ValueError(f"Managed service {self.service_id!r} needs a command")
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError(f"Invalid service URL: {self.base_url!r}")
        if self.startup_timeout_s <= 0 or self.request_timeout_s <= 0:
            raise ValueError("Service timeouts must be positive")


@dataclass(frozen=True)
class ServiceHandle:
    service_id: str
    base_url: str
    request_timeout_s: float
    protocol_version: str
    model_revision: str

    @classmethod
    def from_spec(cls, spec: ServiceSpec) -> "ServiceHandle":
        return cls(
            service_id=spec.service_id,
            base_url=spec.base_url.rstrip("/"),
            request_timeout_s=spec.request_timeout_s,
            protocol_version=spec.protocol_version,
            model_revision=spec.model_revision,
        )


def load_service_specs(
    path: str | Path, *, variables: Mapping[str, str] | None = None
) -> tuple[ServiceSpec, ...]:
    """Load service definitions while expanding only explicit ``${NAME}`` values."""

    config_path = Path(path).expanduser().resolve()
    payload = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    entries = payload.get("services")
    if not isinstance(entries, list):
        raise ValueError(f"Service config {config_path} must contain a services list")
    substitutions = {
        "PROJECT_ROOT": str(config_path.parents[2]),
        "PYTHON": os.environ.get(
            "ROBOLAB_SERVICE_PYTHON",
            os.environ.get("ROBOlab_SERVICE_PYTHON", os.sys.executable),
        ),
        **dict(variables or {}),
    }
    # Remote service endpoints are intentionally supplied by the launcher
    # environment rather than embedded in the repository.  This keeps the
    # Isaac host portable and prevents accidental local model startup.
    remote_host = os.environ.get("REMOTE_HOST")
    remote_defaults = {
        # Derive all endpoints from the deployment host when one is supplied.
        # Localhost remains a compatibility fallback for explicitly selected
        # configs and offline unit tests.
        "SAM3_BASE_URL": f"http://{remote_host}:8114" if remote_host else "http://127.0.0.1:8114",
        "MOLMO_BASE_URL": f"http://{remote_host}:8123/v1" if remote_host else "http://127.0.0.1:8122/v1",
        "CONTACT_GRASPNET_BASE_URL": f"http://{remote_host}:8115" if remote_host else "http://127.0.0.1:8115",
    }
    # Honour deployment-specific port overrides used by .env/startup scripts.
    if remote_host:
        remote_defaults.update(
            {
                "SAM3_BASE_URL": f"http://{remote_host}:{os.environ.get('SAM3_PORT', '8114')}",
                "MOLMO_BASE_URL": f"http://{remote_host}:{os.environ.get('MOLMO_PORT', '8123')}/v1",
                "CONTACT_GRASPNET_BASE_URL": f"http://{remote_host}:{os.environ.get('CONTACT_GRASPNET_PORT', '8115')}",
            }
        )
    substitutions.update(remote_defaults)
    substitutions.update(
        {name: os.environ[name] for name in remote_defaults if name in os.environ}
    )

    def expand(value):
        if isinstance(value, str):
            for name, replacement in substitutions.items():
                value = value.replace(f"${{{name}}}", replacement)
            if "${" in value:
                raise ValueError(f"Unresolved service config variable: {value!r}")
            return value
        if isinstance(value, list):
            return [expand(item) for item in value]
        if isinstance(value, dict):
            return {key: expand(item) for key, item in value.items()}
        return value

    specs = []
    for raw in entries:
        if not isinstance(raw, dict):
            raise TypeError(f"Service entry must be a mapping, got {raw!r}")
        item = expand(raw)
        specs.append(
            ServiceSpec(
                service_id=str(item["service_id"]),
                mode=str(item["mode"]),
                base_url=str(item["base_url"]),
                health_path=str(item.get("health_path", "/health")),
                command=tuple(str(part) for part in item.get("command", ())),
                startup_timeout_s=float(item.get("startup_timeout_s", 120.0)),
                request_timeout_s=float(item.get("request_timeout_s", 30.0)),
                protocol_version=str(item.get("protocol_version", "1")),
                model_revision=str(item.get("model_revision", "unknown")),
                environment={
                    str(key): str(value)
                    for key, value in item.get("environment", {}).items()
                },
            )
        )
    if len({spec.service_id for spec in specs}) != len(specs):
        raise ValueError("Service config contains duplicate service IDs")
    return tuple(specs)


__all__ = ["ServiceHandle", "ServiceSpec", "load_service_specs"]
