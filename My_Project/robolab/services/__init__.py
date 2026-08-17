"""Project-owned model-service contracts and lifecycle management."""

from .contracts import ServiceHandle, ServiceSpec
from .supervisor import ServiceSupervisor

__all__ = ["ServiceHandle", "ServiceSpec", "ServiceSupervisor"]
from .contracts import ServiceHandle, ServiceSpec, load_service_specs
from .supervisor import ServiceSupervisor

__all__ = [
    "ServiceHandle",
    "ServiceSpec",
    "ServiceSupervisor",
    "load_service_specs",
]
