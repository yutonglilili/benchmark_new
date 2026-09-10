from __future__ import annotations

from types import SimpleNamespace

import pytest

from robolab.services.contracts import ServiceSpec, load_service_specs
from robolab.services.supervisor import ServiceSupervisor


class _Response:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_service_config_closes_all_three_project_protocols():
    specs = load_service_specs("configs/agent_tools/services.yaml")
    assert {spec.service_id for spec in specs} == {
        "sam3",
        "contact_graspnet",
        "molmo",
    }
    assert all(spec.command for spec in specs)
    assert all("capx" not in " ".join(spec.command).lower() for spec in specs)


def test_remote_service_defaults_match_documented_tunnel_topology(monkeypatch):
    monkeypatch.setenv("REMOTE_HOST", "10.0.0.20")
    monkeypatch.setenv("SAM3_PORT", "9114")
    monkeypatch.setenv("CONTACT_GRASPNET_PORT", "9115")
    monkeypatch.setenv("MOLMO_PORT", "9123")
    for name in (
        "SAM3_BASE_URL",
        "CONTACT_GRASPNET_BASE_URL",
        "MOLMO_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)

    specs = {
        spec.service_id: spec
        for spec in load_service_specs(
            "configs/agent_tools/services_remote_models.yaml"
        )
    }

    assert specs["sam3"].base_url == "http://10.0.0.20:9114"
    assert specs["contact_graspnet"].base_url == "http://127.0.0.1:9115"
    assert specs["molmo"].base_url == "http://127.0.0.1:9123/v1"


def test_external_service_requires_semantic_revision(monkeypatch, tmp_path):
    spec = ServiceSpec(
        "sam3",
        "external",
        "http://service",
        startup_timeout_s=0.001,
        protocol_version="1",
        model_revision="expected",
    )
    monkeypatch.setattr(
        "robolab.services.supervisor.requests.get",
        lambda *args, **kwargs: _Response(
            {"status": "ok", "protocol_version": "1", "model_revision": "wrong"}
        ),
    )
    monkeypatch.setattr("robolab.services.supervisor.time.sleep", lambda _: None)
    supervisor = ServiceSupervisor((spec,), tmp_path)
    with pytest.raises(TimeoutError, match="failed health check"):
        supervisor.start(("sam3",))


def test_external_service_returns_injected_handle(monkeypatch, tmp_path):
    spec = ServiceSpec(
        "sam3",
        "external",
        "http://service/",
        protocol_version="1",
        model_revision="expected",
    )
    monkeypatch.setattr(
        "robolab.services.supervisor.requests.get",
        lambda *args, **kwargs: _Response(
            {"status": "ok", "protocol_version": "1", "model_revision": "expected"}
        ),
    )
    handles = ServiceSupervisor((spec,), tmp_path).start(("sam3",))
    assert handles["sam3"].base_url == "http://service"
    assert handles["sam3"].model_revision == "expected"
